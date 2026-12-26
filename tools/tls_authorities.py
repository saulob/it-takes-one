"""The certificate authorities for secure connections. The Python of the AppImage knows only the places of one distribution, so the ones of
the others are looked at as well, and a list that comes with the launcher is the last one."""
from __future__ import annotations

import os
import ssl
import sys
from pathlib import Path

SYSTEM_FILES = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem", "/etc/ssl/ca-bundle.pem", "/etc/ssl/cert.pem")
OWN_FILE = "cacert.pem"  # in the launcher's own Python


def files(system=SYSTEM_FILES) -> list[str]:
    chosen = os.environ.get("SSL_CERT_FILE", "")
    return [path for path in (chosen, *system, str(Path(sys.prefix) / OWN_FILE)) if path and os.path.isfile(path)]


def context(system=SYSTEM_FILES) -> ssl.SSLContext:
    if sys.platform == "win32":
        return ssl.create_default_context()
    for path in files(system):
        try:
            return ssl.create_default_context(cafile=path)
        except (OSError, ssl.SSLError):
            continue
    return ssl.create_default_context()
