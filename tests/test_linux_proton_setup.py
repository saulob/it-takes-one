"""The environment of the real Proton tests: pinned downloads, unpacking that stays in its folder, repair. The last class prepares the real one."""
import contextlib
import functools
import hashlib
import http.server
import io
import os
import re
import tarfile
import threading
import unittest
from unittest import mock

from helpers import ROOT, isolated_dir
from linux_setup import ON_LINUX
import proton_env

ALLOWED = os.environ.get("ITO_PROTON_DOWNLOAD") == "1"


class Server(http.server.SimpleHTTPRequestHandler):
    """Sends a file from where the request asks for, and can break off after some bytes."""
    data, limit, asked = b"", None, []

    def do_GET(self):
        begin = re.match(r"bytes=(\d+)-", self.headers.get("Range", ""))
        start = int(begin[1]) if begin else 0
        self.asked.append((start, self.headers.get("User-Agent")))
        self.send_response(206 if begin else 200)
        if begin:
            self.send_header("Content-Range", f"bytes {start}-{len(self.data) - 1}/{len(self.data)}")
        self.send_header("Content-Length", str(len(self.data) - start))
        self.end_headers()
        self.wfile.write(self.data[start:self.limit])

    def log_message(self, *_arguments):
        pass


@unittest.skipUnless(ON_LINUX, "the real Proton is prepared in UbuntuBuild")
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        folder = isolated_dir("proton_env")
        self.temp = folder.__enter__()
        self.addCleanup(folder.__exit__, None, None, None)
        self.addCleanup(mock.patch.stopall)
        mock.patch.dict(os.environ, {"ITO_PROTON_TEST": str(self.temp / "proton-test")}).start()
        self.downloads, self.installed = self.temp / "proton-test/downloads", self.temp / "proton-test/installed"
        self.use(self.archive())

    def archive(self, *more, top="Tool-1"):
        """A small tool; `more` are entries (name, type, link name)."""
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as handle:
            for name, data in ((f"{top}/proton", b"#!/bin/sh\n"), (f"{top}/files/lib/ntdll.so", b"library" * 1000), (f"{top}/version", b"1")):
                entry = tarfile.TarInfo(name)
                entry.size, entry.mode = len(data), 0o755 if name.endswith("proton") else 0o644
                handle.addfile(entry, io.BytesIO(data))
            for name, kind, target in ((f"{top}/files/lib64", tarfile.SYMTYPE, "lib"), *more):
                entry = tarfile.TarInfo(name)
                entry.type, entry.linkname = kind, target
                handle.addfile(entry)
        return buffer.getvalue()

    def use(self, data, **changes):
        self.data = data
        self.pin = {"kind": "Test", "origin": "x", "url": "http://127.0.0.1:9/tool.tar.gz", "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "folder": "Tool-1", "unpacked": 8000, **changes}
        mock.patch.object(proton_env, "components", lambda: {"Tool": self.pin}).start()

    def put(self, data=None):
        self.downloads.mkdir(parents=True, exist_ok=True)
        (self.downloads / "tool.tar.gz").write_bytes(self.data if data is None else data)

    @contextlib.contextmanager
    def server(self, data=None, limit=None):
        handler = type("Handler", (Server,), {"data": self.data if data is None else data, "limit": limit, "asked": []})
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=functools.partial(server.serve_forever, 0.05), daemon=True).start()
            self.pin["url"] = f"http://127.0.0.1:{server.server_port}/tool.tar.gz"
            try:
                yield handler
            finally:
                server.shutdown()

    def prepare(self, allowed=False, thorough=False):
        said = []
        return proton_env.prepare("Tool", allowed, thorough, said.append), said

    def problem(self, reason, allowed=False):
        with self.assertRaisesRegex(proton_env.Problem, reason):
            self.prepare(allowed)

    def test_a_download_is_kept_and_used_again_without_the_network(self):
        with self.server() as server:
            folder, _said = self.prepare(allowed=True)
        self.assertEqual([agent for _start, agent in server.asked], [proton_env.AGENT])
        self.assertEqual((folder / "files/lib64/ntdll.so").read_bytes(), b"library" * 1000)
        self.assertTrue(os.access(folder / "proton", os.X_OK))
        self.assertEqual(self.prepare()[1], [f"Tool: ready, {folder}"])
        self.assertEqual(sorted(path.name for path in self.installed.iterdir()), ["Tool-1"])

    def test_nothing_is_downloaded_without_leave(self):
        with self.server() as server:
            self.problem("Prepare it with .*linux-proton-setup")
        self.assertEqual(server.asked, [])

    def test_an_interrupted_download_goes_on_where_it_stopped(self):
        with self.server(limit=100):
            self.problem("could not be downloaded", allowed=True)
        self.assertEqual((self.downloads / "tool.tar.gz.part").stat().st_size, 100)
        with self.server() as server:
            self.prepare(allowed=True)
        self.assertEqual([start for start, _agent in server.asked], [100])

    def test_other_bytes_are_never_used(self):
        with self.server(data=self.data[:-1] + b"x"):
            self.problem("does not have the pinned SHA-256", allowed=True)
        self.assertEqual(list(self.downloads.iterdir()), [])
        self.assertFalse(self.installed.exists())

    def test_a_damaged_download_is_fetched_again(self):
        self.put(b"broken")
        self.problem("Prepare it")
        with self.server():
            self.assertTrue(self.prepare(allowed=True)[0].is_dir())

    def test_an_archive_cannot_leave_its_folder(self):
        outside = self.temp / "outside"
        for name, kind, target in (("../outside", tarfile.SYMTYPE, "x"), ("Tool-1/../../outside", tarfile.DIRTYPE, ""), (str(outside), tarfile.DIRTYPE, ""), ("Other/file", tarfile.REGTYPE, ""),
                                   ("Tool-1/up", tarfile.SYMTYPE, "../../outside"), ("Tool-1/neighbour", tarfile.SYMTYPE, "../Other"), ("Tool-1/etc", tarfile.SYMTYPE, "/etc"), ("Tool-1/hard", tarfile.LNKTYPE, "../../outside"),
                                   ("Tool-1/disk", tarfile.BLKTYPE, ""), ("Tool-1/pipe", tarfile.FIFOTYPE, "")):
            with self.subTest(name=name, target=target):
                self.use(self.archive((name, kind, target)))
                self.put()
                self.problem("archive|could not be unpacked", allowed=True)
                self.assertEqual(list(self.installed.iterdir()), [])
                self.assertFalse(os.path.lexists(outside))

    def test_unpacking_that_was_interrupted_is_done_again(self):
        self.put()
        (self.installed / ".part-old/Tool-1").mkdir(parents=True)
        (self.installed / "Tool-1").mkdir()
        self.problem("not unpacked")
        self.assertTrue((self.prepare(allowed=True)[0] / "version").is_file())
        self.assertEqual(sorted(path.name for path in self.installed.iterdir()), ["Tool-1"])

    def test_a_damaged_or_other_version_is_replaced_and_new_files_are_no_damage(self):
        self.put()
        folder, _said = self.prepare(allowed=True)
        (folder / "var").mkdir()
        (folder / "var/unpacked by the runtime").write_bytes(b"x")
        self.assertIn("ready", self.prepare()[1][0])
        (folder / "version").unlink()
        self.problem(r"1 file\(s\) changed, such as version")
        folder, _said = self.prepare(allowed=True)
        (folder / "files/lib/ntdll.so").write_bytes(b"LIBRARY" * 1000)
        self.assertIn("ready", self.prepare()[1][0])
        self.assertIn("such as files/lib/ntdll.so", self.prepare(allowed=True, thorough=True)[1][-1])
        self.pin = {**self.pin, "sha256": "0" * 64}
        self.problem("another version")

    def test_a_full_disk_is_said_before_the_download(self):
        with self.server() as server, mock.patch.object(proton_env.shutil, "disk_usage", lambda _path: mock.Mock(free=1000)):
            self.problem(r"needs 1\.0 GB free and there are 0\.0", allowed=True)
        self.assertEqual(server.asked, [])


class PinTests(unittest.TestCase):
    def test_the_pins_name_official_sources_and_whole_hashes(self):
        for name, pin in proton_env.components().items():
            with self.subTest(name):
                self.assertRegex(pin["url"], r"^https://(github\.com/GloriousEggroll/proton-ge-custom/releases/download|repo\.steampowered\.com/steamrt\d/images)/")
                self.assertNotIn("latest", pin["url"])
                self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        self.assertNotIn("--insecure", (ROOT / "tests/proton_env.py").read_text(encoding="utf-8"))


@unittest.skipUnless(ON_LINUX and ALLOWED, "asked for by linux-proton-setup only")
class EnvironmentTests(unittest.TestCase):
    def test_the_real_one_is_complete_and_runs_here(self):
        for name, value in proton_env.facts().items():
            print(f"{name}: {value}", flush=True)
        self.assertNotIn(str(ROOT), str(proton_env.base()))
        for name, pin in proton_env.components().items():
            folder = proton_env.prepare(name, allowed=True, thorough=True)
            print(f"{name}: {pin['kind']}, {pin['size']} bytes from {pin['url']}, SHA-256 {pin['sha256']}, published in {pin['published']}, {proton_env.size_of(folder) / 1e9:.2f} GB in {folder}", flush=True)
        import proton_setup
        self.assertEqual(proton_setup.why_not(), "")


if __name__ == "__main__":
    unittest.main()
