"""The Python of the AppImage, as tools/package-linux.sh stages it: complete, alone, and not disturbed by what the player's system sets."""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import ROOT, common, isolated_dir

import elf_file
import linux_package
import package_launcher

APPDIR = Path(os.environ.get("ITO_TEST_APPDIR") or "/nonexistent")
TOOLS = [name.removesuffix(".py") for name in package_launcher.TOOLS]
PIN = linux_package.pins("launcher/python-runtime-linux.txt")
# A Python of the player that would break the launcher if any of it were used.
FOREIGN = {"PYTHONHOME": "/usr", "PYTHONPATH": "/foreign", "PYTHONSTARTUP": "/foreign/start.py", "PYTHONUSERBASE": "/foreign", "PYTHONNOUSERSITE": "", "LD_LIBRARY_PATH": "/foreign/lib",
           "PYTHONINSPECT": "1", "PYTHONWARNINGS": "error"}
IMPORTS = """
import importlib, json, os, sys
sys.path.insert(0, sys.argv[1])
modules = json.loads(sys.argv[2])
for name in modules:
    importlib.import_module(name)
outside = sorted({getattr(module, '__file__', None) or '' for module in list(sys.modules.values())} - {''})
print(json.dumps({"version": sys.version.split()[0], "prefix": sys.prefix, "executable": sys.executable, "path": sys.path, "files": outside}))
"""


@unittest.skipUnless(APPDIR.is_dir(), "no AppDir: tools/test.ps1 -Filter linux-python-runtime makes one")
class RuntimeTests(unittest.TestCase):
    runtime = APPDIR / linux_package.RUNTIME
    tools = APPDIR / linux_package.SHARE / "app" / "tools"
    python = runtime / "bin" / "python3"

    def run_python(self, code, *arguments, python=None, environment=None, options=("-I", "-B")):
        variables = {"PATH": "/nonexistent", "HOME": "/nonexistent", "LANG": "C", **(environment or {})}
        done = subprocess.run([str(python or self.python), *options, "-c", code, *map(str, arguments)], env=variables, capture_output=True, text=True, encoding="utf-8", timeout=30, stdin=subprocess.DEVNULL)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def imported(self, **options):
        return json.loads(self.run_python(IMPORTS, self.tools, json.dumps(TOOLS), **options))

    def assert_own(self, told, runtime=None, tools=None):
        runtime, tools = str(runtime or self.runtime), str(tools or self.tools)
        self.assertEqual((told["version"], told["prefix"]), (PIN["version"], runtime))
        self.assertEqual([path for path in told["files"] if not path.startswith((runtime + "/", tools + "/"))], [])

    def test_every_tool_of_the_launcher_is_imported_without_a_python_of_the_system(self):
        self.assert_own(self.imported())

    def test_a_foreign_python_in_the_environment_changes_nothing(self):
        self.assert_own(self.imported(environment=FOREIGN))

    def test_the_parts_the_launcher_uses(self):
        self.assertEqual(self.run_python("import bz2, ctypes, hashlib, lzma, ssl, zlib; data = bytes(range(256)) * 64; "
                                         "assert all(codec.decompress(codec.compress(data)) == data for codec in (zlib, bz2, lzma)); "
                                         "assert ctypes.CDLL(None).getpid() == __import__('os').getpid(); "
                                         "print(hashlib.sha256(b'abc').hexdigest()[:8], hashlib.md5(b'abc').hexdigest()[:8], ssl.OPENSSL_VERSION.split()[0], ssl.HAS_TLSv1_3)").split(),
                         ["ba7816bf", "90015098", "OpenSSL", "True"])

    def test_a_secure_connection_to_this_pc(self):
        """The certificate is made here, so nothing is asked of the network."""
        with isolated_dir("tls") as temp:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                            "-keyout", str(temp / "key.pem"), "-out", str(temp / "cert.pem")], check=True, capture_output=True, timeout=30, env={k: v for k, v in os.environ.items() if k != "LD_LIBRARY_PATH"})
            code = """
import http.server, os, ssl, sys, threading
sys.path.insert(0, sys.argv[1])
import http.client, tls_authorities
class Answer(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header('Content-Length', '2'); self.end_headers(); self.wfile.write(b'ok')
    def log_message(self, *_args): pass
server = http.server.HTTPServer(('127.0.0.1', 0), Answer)
secure = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); secure.load_cert_chain(sys.argv[2] + '/cert.pem', sys.argv[2] + '/key.pem')
server.socket = secure.wrap_socket(server.socket, server_side=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
def ask():
    connection = http.client.HTTPSConnection('localhost', server.server_port, context=tls_authorities.context(), timeout=5)
    connection.request('GET', '/'); return connection.getresponse().read().decode()
try: print(ask())
except ssl.SSLCertVerificationError: print('refused')
os.environ['SSL_CERT_FILE'] = sys.argv[2] + '/cert.pem'
print(ask())
"""
            self.assertEqual(self.run_python(code, self.tools, temp).split(), ["refused", "ok"])

    def test_it_runs_from_a_read_only_folder_with_spaces_and_other_letters(self):
        with isolated_dir("runtime") as temp:
            base = temp / "Jogos do João 日本 (1)"
            shutil.copytree(APPDIR / linux_package.SHARE, base / "it-takes-one", symlinks=True)
            try:
                for path in [*base.rglob("*"), base]:
                    if not path.is_symlink():
                        path.chmod(path.stat().st_mode & ~0o222)
                runtime, tools = base / "it-takes-one/runtime", base / "it-takes-one/app/tools"
                told = json.loads(self.run_python(IMPORTS, tools, json.dumps(TOOLS), python=runtime / "bin/python3", environment={"LANG": "C.UTF-8"}))
                self.assert_own(told, runtime, tools)
            finally:
                for path in [base, *base.rglob("*")]:
                    if path.is_dir() and not path.is_symlink():
                        path.chmod(0o755)
            self.assertEqual([path for path in base.rglob("*") if path.name == "__pycache__" or path.suffix == ".pyc"], [])
            shutil.rmtree(temp / base.name)

    def test_the_program_of_the_launcher_answers(self):
        with isolated_dir("backend") as temp:
            done = subprocess.run([str(self.python), "-I", "-B", str(self.tools / "launcher_backend.py"), "status", "--root", str(temp / "It Takes One")], capture_output=True, text=True, encoding="utf-8",
                                  timeout=30, stdin=subprocess.DEVNULL, env={"PATH": "/nonexistent", "HOME": str(temp / "home")})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("@ito\tresult\tok=1", done.stdout)
            told = done.stdout
            self.assertNotIn("Traceback", told + done.stderr)

    def test_the_names_of_the_modules_have_the_right_case(self):
        names = {path.name for path in self.tools.iterdir()}
        self.assertEqual(names, set(package_launcher.TOOLS))
        for path in self.tools.iterdir():
            for name in re.findall(r"^(?:import|from) (\w+)", path.read_text(encoding="utf-8"), re.M):
                close = {item for item in names if item.lower() == f"{name}.py".lower()}
                self.assertLessEqual(close, {f"{name}.py"}, path.name)

    def test_no_program_of_windows_and_nothing_unneeded(self):
        files = {path.relative_to(self.runtime).as_posix(): path for path in self.runtime.rglob("*") if path.is_file() and not path.is_symlink()}
        self.assertEqual([name for name, path in files.items() if path.read_bytes()[:2] == b"MZ"], [])
        for part in ("test", "tkinter", "idlelib", "ensurepip", "site-packages", "__pycache__", "include"):
            self.assertEqual([name for name in files if part in name.split("/")], [], part)
        program = elf_file.read((self.runtime / "bin" / linux_package.PYTHON).read_bytes())
        self.assertLessEqual(elf_file.version_key(elf_file.newest(program, "GLIBC")), (2, 31))

    def test_the_origin_is_pinned(self):
        self.assertRegex(PIN["url"], r"^https://github\.com/astral-sh/python-build-standalone/releases/download/\d{8}/cpython-3\.\d+\.\d+%2B\d{8}-x86_64-unknown-linux-gnu-install_only\.tar\.gz$")
        self.assertIn(PIN["version"], PIN["url"])
        self.assertRegex(PIN["sha256"], r"^[0-9a-f]{64}$")
        self.assertIn(PIN["version"], (ROOT / "packaging/linux/licenses/Python components.txt").read_text(encoding="utf-8"))
        with isolated_dir("pin") as temp:
            other = temp / "python.tar.gz"
            other.write_bytes(b"another Python")
            with self.assertRaisesRegex(linux_package.PackageError, "pinned SHA-256"):
                linux_package.fill_runtime(temp / "runtime", other, PIN["sha256"])
            self.assertFalse((temp / "runtime").exists())
            self.assertNotEqual(common.sha256_of(other), PIN["sha256"])


if __name__ == "__main__":
    sys.exit(unittest.main())
