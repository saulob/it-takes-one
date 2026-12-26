"""The build log and the raw event names carry no account data, in Windows PowerShell 5.1 and PowerShell 7. All names here are fictional."""
import os
import re
import shutil
import subprocess
import unittest

from helpers import FOLDERS, REAL_GAMES, ROOT, isolated_dir

HOSTS = {name: shutil.which(name) for name in ("powershell", "pwsh")}
FULL_HEADER = """**********************
Início da transcrição do Windows PowerShell
Hora de início: 20260102030405
Nome de usuário: FICTION-PC\\fiction.player
Usuário RunAs: FICTION-PC\\fiction.player
Nome da Configuração:
Computador: FICTION-PC (Microsoft Windows NT 10.0.26200.0)
Aplicativo Host: powershell.exe -File C:\\Users\\fiction.player\\build.ps1
ID do Processo: 4242
**********************
"""
MINIMAL = "**********************\nPowerShell transcript start\nStart time: 20260102030405\n**********************\n"


class SharedTextTests(unittest.TestCase):
    """Nothing the repository shares says where this PC keeps the game, its copies or its logs."""

    @classmethod
    def setUpClass(cls):
        cls.texts = {}
        for pattern in ("README.md", "docs/*.md", "config/*.json", "tools/*.py", "tools/*.ps1", "launcher/src/*", "launcher/tests/*", "mod/*.json",
                        "mod/Script/**/*.as", "mod/patches/**/*.diff", "mod/variants/**/*.diff", "tests/*.py"):
            for path in ROOT.glob(pattern):
                if path.is_file() and path != ROOT / "config" / "local.json":
                    cls.texts[path.relative_to(ROOT).as_posix()] = path.read_text(encoding="utf-8", errors="replace")

    def test_absolute_paths_are_only_examples(self):
        folder = re.compile(r"(?<![A-Za-z])([A-Za-z]:(?:\\+|/)(?!/)[\w.-]+)")
        for name, text in self.texts.items():
            if not name.startswith(("tests/", "launcher/tests/")):
                found = {re.sub(r"[\\/]+", "/", path) for path in folder.findall(text)}
                self.assertEqual({path for path in found if not path.startswith(("D:/", "C:/msys64"))}
                                 - ({"C:/windows", "C:/users"} if name == "tools/proton.py" else set()), set(), name)

    def test_no_file_names_a_folder_of_this_pc(self):
        folders = {str(path) for path in [*FOLDERS.values(), *REAL_GAMES] if len(str(path)) > 3 and not str(path).startswith(str(ROOT))}
        for name, text in self.texts.items():
            plain = re.sub(r"[\\/]+", "/", text).lower()
            self.assertEqual([folder for folder in folders if re.sub(r"[\\/]+", "/", folder).lower() in plain], [], name)


@unittest.skipUnless(any(HOSTS.values()), "PowerShell is not available")
class BuildLogTests(unittest.TestCase):
    def run_in(self, host, root, code):
        environment = {**os.environ, "TEMP": str(root).replace("/", "\\"), "TMP": str(root).replace("/", "\\"), "USERDOMAIN": "FICTION-PC", "USERNAME": "fiction.player"}
        result = subprocess.run([HOSTS[host], "-NoProfile", "-NonInteractive", "-Command", f". '{ROOT / 'tools' / '_common.ps1'}'; {code}"], capture_output=True, timeout=30,
                                stdin=subprocess.DEVNULL, env=environment, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(result.returncode, 0, (result.stdout + result.stderr).decode(errors="replace"))
        return result.stdout.decode(errors="replace")

    def each(self):
        for host, path in HOSTS.items():
            if path:
                with self.subTest(host), isolated_dir("buildlog") as root:
                    yield host, root

    def test_a_build_log_names_neither_the_user_nor_the_machine(self):
        for host, root in self.each():
            logs = root / "logs"
            self.run_in(host, root, f"Start-ItoBuildLog '{logs}' 'update'; Write-Host 'copied C:\\Users\\fiction.player\\AppData\\x.pak for FICTION-PC\\fiction.player'; Stop-ItoBuildLog 0")
            text = (logs / "build" / "build_001.log").read_text(encoding="utf-8-sig")
            for secret in ("fiction.player", "FICTION-PC", os.environ.get("COMPUTERNAME", "FICTION-PC"), "NonInteractive"):
                self.assertNotIn(secret, text)
            for kept in ("Mode:      update", "copied C:\\Users\\<user>\\AppData\\x.pak for <user>", "Result:    success, exit code 0"):
                self.assertIn(kept, text)
            self.assertEqual([p.name for p in root.iterdir()], ["logs"], "no transcript is left in the temp folder")

    def test_a_build_cut_short_leaves_no_header_in_the_logs_folder(self):
        for host, root in self.each():
            logs = root / "logs"
            self.run_in(host, root, f"Start-ItoBuildLog '{logs}' 'update'; [Environment]::Exit(0)")
            text = (logs / "build" / "build_001.log").read_text(encoding="utf-8-sig")
            for secret in ("RunAs", "NonInteractive", os.environ.get("COMPUTERNAME", "FICTION-PC")):
                self.assertNotIn(secret, text)

    def test_the_full_header_is_dropped_in_any_language_and_the_minimal_one_stays(self):
        for host, root in self.each():
            for name, text in (("full", FULL_HEADER + "==> Checking\n"), ("minimal", MINIMAL + "==> Checking\n"), ("none", "==> Checking\n")):
                (root / f"{name}.txt").write_text(text, encoding="utf-8")
            self.run_in(host, root, "foreach ($name in 'full', 'minimal', 'none') { [IO.File]::WriteAllText((Join-Path $env:TEMP \"$name.out\"), (Hide-ItoTranscript ([IO.File]::ReadAllText((Join-Path $env:TEMP \"$name.txt\"))))) }")
            out = {name: (root / f"{name}.out").read_text(encoding="utf-8") for name in ("full", "minimal", "none")}
            self.assertEqual((out["full"], out["none"]), ("==> Checking\n", "==> Checking\n"))
            self.assertEqual(out["minimal"], MINIMAL + "==> Checking\n")

    def test_every_error_and_tool_line_of_the_build_is_hidden_as_it_is_written(self):
        build = (ROOT / "tools" / "build.ps1").read_text(encoding="utf-8-sig")
        for line in build.splitlines():
            if re.search(r'Write-Host .*(\$_\.Exception|\$Text\b|\$line\b)', line) and "Receive-Ito" not in line and "param(" not in line:
                self.assertIn("Hide-ItoUserName", line)


class EventNameTests(unittest.TestCase):
    def test_no_mod_event_carries_a_full_path(self):
        """Event texts become file names in ito_events, which no redaction rewrites."""
        for path in (ROOT / "mod" / "Script").rglob("*.as"):
            self.assertNotIn("ConvertRelativePathToFull", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
