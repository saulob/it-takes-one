"""POST requests to the bug report service. Windows' own HTTP client is used where there is one: it follows the system's proxy and gets
certificate authorities a new installation of Windows does not have yet, which Python does not."""
from __future__ import annotations

import ctypes
import functools
import sys
import threading
import time
import urllib.parse
from dataclasses import dataclass, field

CONNECT_SECONDS, SEND_SECONDS, RECEIVE_SECONDS, TOTAL_SECONDS = 8, 15, 20, 30
MOST_REPLY_BYTES = 256 * 1024
TIMEOUT, CERTIFICATE, UNREACHABLE, CANCELLED = "timeout", "certificate", "offline", "cancelled"


class RequestError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(detail or kind)
        self.kind = kind


@dataclass
class Reply:
    status: int
    body: bytes


@dataclass
class Cancel:
    """Set from another thread; a request that is waiting ends at once."""
    event: threading.Event = field(default_factory=threading.Event)
    stop: object = None

    def __call__(self) -> None:
        self.event.set()
        stop = self.stop
        if stop is not None:
            stop()

    def check(self) -> None:
        if self.event.is_set():
            raise RequestError(CANCELLED)


def post(url: str, headers: dict[str, str], body: bytes, cancel: Cancel | None = None) -> Reply:
    cancel = cancel or Cancel()
    cancel.check()
    try:
        return (_post_windows if sys.platform == "win32" else _post_python)(urllib.parse.urlsplit(url), headers, body, cancel)
    except RequestError:
        cancel.check()
        raise
    finally:
        cancel.stop = None


def _hang_up(open_socket) -> None:
    """Closing it would not wake the thread that waits for the answer."""
    import socket
    try:
        open_socket.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def _post_python(address: urllib.parse.SplitResult, headers: dict[str, str], body: bytes, cancel: Cancel) -> Reply:
    import http.client
    import ssl
    import tls_authorities
    plain = address.scheme == "http"
    connection = (http.client.HTTPConnection(address.hostname, address.port, timeout=RECEIVE_SECONDS) if plain else
                  http.client.HTTPSConnection(address.hostname, address.port, timeout=RECEIVE_SECONDS, context=tls_authorities.context()))
    try:
        connection.connect()
        cancel.stop = functools.partial(_hang_up, connection.sock)
        cancel.check()
        connection.request("POST", address.path, body, headers)
        answer = connection.getresponse()
        content = answer.read(MOST_REPLY_BYTES + 1)
    except TimeoutError as error:
        raise RequestError(TIMEOUT, str(error)) from None
    except ssl.SSLError as error:
        raise RequestError(CERTIFICATE, str(error)) from None
    except (OSError, http.client.HTTPException, AttributeError, ValueError) as error:
        raise RequestError(UNREACHABLE, str(error)) from None
    finally:
        connection.close()
    if len(content) > MOST_REPLY_BYTES:
        raise RequestError(UNREACHABLE, "the answer is too long")
    return Reply(answer.status, content)


# winhttp.h
ACCESS_AUTOMATIC_PROXY, FLAG_SECURE = 4, 0x00800000
OPTION_REDIRECT_POLICY, REDIRECT_NEVER = 88, 0
OPTION_SECURE_PROTOCOLS, TLS_1_2, TLS_1_3 = 84, 0x0800, 0x2000
QUERY_STATUS_NUMBER = 19 | 0x20000000
ERROR_TIMEOUT = 12002
CERTIFICATE_ERRORS = {12037, 12038, 12044, 12045, 12057, 12157, 12169, 12170, 12175, 12179}


def _winhttp():
    from ctypes import wintypes
    library = ctypes.WinDLL("winhttp", use_last_error=True)
    handle, text, number, pointer = ctypes.c_void_p, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p
    for name, result, arguments in (
            ("Open", handle, [text, number, text, text, number]), ("Connect", handle, [handle, text, wintypes.WORD, number]),
            ("OpenRequest", handle, [handle, text, text, text, text, pointer, number]), ("CloseHandle", wintypes.BOOL, [handle]),
            ("SetTimeouts", wintypes.BOOL, [handle, *[ctypes.c_int] * 4]), ("SetOption", wintypes.BOOL, [handle, number, pointer, number]),
            ("SendRequest", wintypes.BOOL, [handle, text, number, pointer, number, number, ctypes.c_size_t]), ("ReceiveResponse", wintypes.BOOL, [handle, pointer]),
            ("QueryHeaders", wintypes.BOOL, [handle, number, text, pointer, pointer, pointer]), ("QueryDataAvailable", wintypes.BOOL, [handle, pointer]),
            ("ReadData", wintypes.BOOL, [handle, pointer, number, pointer])):
        function = getattr(library, f"WinHttp{name}")
        function.restype, function.argtypes = result, arguments
    return library


def _post_windows(address: urllib.parse.SplitResult, headers: dict[str, str], body: bytes, cancel: Cancel) -> Reply:
    http = _winhttp()
    opened: list[int] = []
    closing = threading.Lock()

    def close() -> None:
        with closing:
            while opened:
                http.WinHttpCloseHandle(opened.pop())

    def checked(result):
        if not result:
            code = ctypes.get_last_error()
            raise RequestError(TIMEOUT if code == ERROR_TIMEOUT else CERTIFICATE if code in CERTIFICATE_ERRORS else UNREACHABLE, f"WinHTTP error {code}")
        return result

    def keep(handle):
        with closing:
            opened.append(checked(handle))
        return handle

    def option(handle, name: int, value: int) -> None:
        number = ctypes.c_ulong(value)
        http.WinHttpSetOption(handle, name, ctypes.byref(number), ctypes.sizeof(number))

    # Closing the handles from the other thread ends a call that is waiting.
    cancel.stop = close
    deadline = time.monotonic() + TOTAL_SECONDS
    try:
        library_session = keep(http.WinHttpOpen(headers.get("User-Agent", ""), ACCESS_AUTOMATIC_PROXY, None, None, 0))
        http.WinHttpSetTimeouts(library_session, *(seconds * 1000 for seconds in (CONNECT_SECONDS, CONNECT_SECONDS, SEND_SECONDS, RECEIVE_SECONDS)))
        option(library_session, OPTION_SECURE_PROTOCOLS, TLS_1_2 | TLS_1_3)
        secure = address.scheme == "https"
        connection = keep(http.WinHttpConnect(library_session, address.hostname, address.port or (443 if secure else 80), 0))
        request = keep(http.WinHttpOpenRequest(connection, "POST", address.path, None, None, None, FLAG_SECURE if secure else 0))
        option(request, OPTION_REDIRECT_POLICY, REDIRECT_NEVER)
        lines = "".join(f"{name}: {value}\r\n" for name, value in headers.items() if name != "User-Agent")
        cancel.check()
        checked(http.WinHttpSendRequest(request, lines, 0xFFFFFFFF, body, len(body), len(body), 0))
        checked(http.WinHttpReceiveResponse(request, None))
        status, size = ctypes.c_ulong(), ctypes.c_ulong(4)
        checked(http.WinHttpQueryHeaders(request, QUERY_STATUS_NUMBER, None, ctypes.byref(status), ctypes.byref(size), None))
        content = b""
        while True:
            if time.monotonic() > deadline:
                raise RequestError(TIMEOUT)
            available = ctypes.c_ulong()
            checked(http.WinHttpQueryDataAvailable(request, ctypes.byref(available)))
            if not available.value:
                return Reply(status.value, content)
            if len(content) + available.value > MOST_REPLY_BYTES:
                raise RequestError(UNREACHABLE, "the answer is too long")
            part, read = ctypes.create_string_buffer(available.value), ctypes.c_ulong()
            checked(http.WinHttpReadData(request, part, available.value, ctypes.byref(read)))
            content += part.raw[:read.value]
    finally:
        cancel.stop = None
        close()
