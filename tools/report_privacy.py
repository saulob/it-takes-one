"""Takes what could identify a person out of the text of a bug report. Paths keep the part that helps a diagnosis, such as
<game>\\Nuts\\Binaries\\Win64\\ItTakesTwo.exe."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session  # noqa: E402

LONGEST_LINE = 4000
# Ordinary words in a log, and the names of the placeholders themselves.
GENERIC_NAMES = {"admin", "administrator", "default", "game", "guest", "root", "localhost", "owner", "player", "public", "steam", "user", "windows", "workgroup",
                 "launcher", "library", "home", "folder", "deck", "steamdeck", "steamuser", "name", "address", "hidden", "cody", "may"}
SYSTEM_FOLDERS = {"windows", "program files", "program files (x86)", "programdata"}
SEPARATOR = r"[\\/]+"
GAME_PROGRAM = re.compile(r"(?<!\w)([A-Za-z]:[\\/][^:*?\"<>|\r\n]*?)[\\/]+Nuts[\\/]+(?:Binaries|Content|Script)\b", re.I)
LIBRARY = re.compile(r"(?<![\w.>/])((?:/(?:[^/:\"<>|\r\n]|<user>)+)+?)/+(?=steamapps/|Nuts/(?:Binaries|Content|Script)\b)")
PROFILE = re.compile(r"(?<!\w)[A-Za-z]:[\\/]+Users[\\/]+[^\\/:*?\"<>|\r\n,;)]+|(?<![\w.])/(?:home|Users)/[^/\s:\"<>|]+", re.I)
MOUNTED = re.compile(r"(?<![\w.>/])/(?:run/media|media|mnt)/(?:[^/:\"<>|\r\n]+/)+", re.I)
NETWORK = re.compile(r"(?<![\w:\\/>])\\\\+(?=\w)(?:[^\\/:*?\"<>|\r\n]+[\\/]+)+")
LOCAL = re.compile(r"(?<!\w)[A-Za-z]:([\\/]+)((?:[^\\/:*?\"<>|\r\n]+[\\/]+)*)")
AUTHORIZATION = re.compile(r"(\bauthorization[\"']?\s*[=:]\s*).+", re.I)
BEARER = re.compile(r"\b(bearer\s+)[^\s\"',;]+", re.I)
WEB_TOKEN = re.compile(r"\beyJ[\w-]{8,}\.[\w-]+\.[\w-]*")
LABEL = (r"(?<!\w)(?:[\w-]{0,32}(?:secret|password|passwd|passphrase|pwd|token|cookie|credential)[\w-]{0,32}"
         r"|(?:api|access|private|session|client|auth)[_ -]?key|(?:access|auth|session|refresh)[_-]?ticket"
         r"|(?:user|computer|machine)[ _-]?name|machine[ _-]?id|login[ _-]?id"
         r"|(?:epic|ea|origin|nucleus|persona|steam|user|account|player)[ _-]?(?:account)?[ _-]?id)[\"']?")
VALUE = r"[^\s\"',;&)}\]]+"
LABELLED = re.compile(rf"({LABEL}\s*[=:]\s*[\"']?){VALUE}", re.I)
LABELLED_BELOW = re.compile(rf"({LABEL}[ \t]*[=:][ \t]*[\"']?[ \t]*\n[ \t]*[\"']?){VALUE}", re.I)
E_MAIL = re.compile(r"[\w.+%-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+")
STEAM_ID = re.compile(r"7656119\d{10}|\bSTEAM_[0-5]:[01]:\d+\b|\[?\bU:1:\d+\]?")
OCTET = r"(?:25[0-5]|2[0-4]\d|1?\d?\d)"
IPV4 = re.compile(rf"(?<![\d.])(?:{OCTET}\.){{3}}{OCTET}(?![\d.])")
IPV6 = re.compile(r"(?<![\w:])(?=[0-9a-f:]*\d)(?:(?:[0-9a-f]{1,4}:){7}[0-9a-f]{1,4}|[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6}::(?:[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6})?)(?![\w:])", re.I)
MAC = re.compile(r"(?<![\w:-])[0-9a-f]{2}(?:[:-][0-9a-f]{2}){5}(?![\w:-])", re.I)
# A dotted number after one of these, and every 1.0.0.x, is a version of a program or of the game.
VERSION_BEFORE = re.compile(r"(?:version|ver|driver|build|v|sdk|api|windows|nt|directx|vulkan)[\s:=(]*$", re.I)
KEPT_ADDRESS = re.compile(r"^(?:0|127|1\.0\.0)\.")
# The same, cut by a line break in the middle.
SPLIT = ((re.compile(r"7656119(?:\n?\d){10}"), "<steam id>"),
         (re.compile(r"[\w.+%-]{1,64}\n?@\n?[A-Za-z0-9-]{1,63}(?:\n?\.\n?[A-Za-z0-9-]{1,63})+"), "<e-mail>"),
         (re.compile(rf"(?<![\d.])(?:{OCTET}\n?\.\n?){{3}}{OCTET}(?![\d.])"), "<address>"))


def _address(match: re.Match) -> str:
    return match[0] if KEPT_ADDRESS.match(match[0]) or VERSION_BEFORE.search(match.string[max(0, match.start() - 24):match.start()]) else "<address>"


def _local(match: re.Match) -> str:
    separator, folders = match.groups()
    if re.split(SEPARATOR, folders, maxsplit=1)[0].lower() in SYSTEM_FOLDERS:
        return match[0]
    return "<folder>" + (re.search(SEPARATOR + "$", folders)[0] if folders else separator)


def _host_name() -> str:
    return "" if sys.platform == "win32" else os.uname().nodename.partition(".")[0]


class Scrubber:
    def __init__(self, root: Path, environment=os.environ, games=()):
        homes = [environment.get(key, "") for key in ("USERPROFILE", "HOME")]
        self.known = [(str(root), "<launcher>"), *[(str(game), "<game>") for game in games if game], *[(home, "<home>") for home in homes]]
        names = {environment.get(key, "") for key in ("USERNAME", "USER", "LOGNAME", "COMPUTERNAME", "USERDOMAIN", "HOSTNAME")} | {_host_name()} | {re.split(SEPARATOR, home.rstrip("\\/"))[-1] for home in homes}
        names = sorted((name for name in names if len(name) > 2 and name.lower() not in GENERIC_NAMES), key=len, reverse=True)
        self.names = self._words(map(re.escape, names)) if names else None
        self.split_names = self._words("\n?".join(map(re.escape, name)) for name in names) if names else None

    @staticmethod
    def _words(names) -> re.Pattern:
        return re.compile(r"(?<![^\W_])(?:" + "|".join(names) + r")(?![^\W_])", re.I)

    def _folders(self, text: str) -> list[tuple[re.Pattern, str]]:
        known = {**dict(self.known), **{match[1]: "<game>" for match in GAME_PROGRAM.finditer(text)}}
        # The log has some of them without the player's name already.
        known.update({session.redact(path): token for path, token in known.items()})
        for match in LIBRARY.finditer(text):
            known.setdefault(match[1], "<library>" if text.startswith("steamapps/", match.end()) else "<game>")
        known = {path.rstrip("\\/"): token for path, token in known.items()}
        return [(re.compile(r"(?<!\w)" + SEPARATOR.join(map(re.escape, re.split(SEPARATOR, path))) + r"(?!\w)", re.I), token)
                for path, token in sorted(known.items(), key=lambda item: len(item[0]), reverse=True) if len(path) > 2]

    def _line(self, text: str, folders) -> str:
        text = "".join(char if char == "\t" or char.isprintable() else " " for char in text).rstrip()
        note = ""
        if len(text) > LONGEST_LINE:
            # Cut between words, so no half of a name or an address is left that the patterns would miss.
            kept = text[:LONGEST_LINE]
            kept = kept.rpartition(" ")[0] or kept
            note = f" [... {len(text) - len(kept)} characters left out]"
            text = kept
        for pattern, token in folders:
            text = pattern.sub(lambda _match, token=token: token, text)
        text = LOCAL.sub(_local, NETWORK.sub(r"<network path>\\", MOUNTED.sub("<folder>/", PROFILE.sub("<home>", text))))
        text = LABELLED.sub(r"\1<hidden>", WEB_TOKEN.sub("<hidden>", BEARER.sub(r"\1<hidden>", AUTHORIZATION.sub(r"\1<hidden>", text))))
        text = STEAM_ID.sub("<steam id>", E_MAIL.sub("<e-mail>", session.redact(text)))
        text = IPV6.sub("<address>", MAC.sub("<address>", IPV4.sub(_address, text)))
        return (self.names.sub("<name>", text) if self.names else text) + note

    def text(self, text: str) -> str:
        folders = self._folders(text)
        text = "\n".join(self._line(line, folders) for line in text.splitlines())
        text = LABELLED_BELOW.sub(r"\1<hidden>", text)
        for pattern, token in (*SPLIT, *([(self.split_names, "<name>")] if self.split_names else [])):
            text = pattern.sub(lambda match, token=token: f"{token}\n" if "\n" in match[0] else match[0], text)
        return text

    def line(self, text: str) -> str:
        return self.text(text).replace("\n", " ")
