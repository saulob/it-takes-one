"""The bug report service as a project: its own configuration, no secret, and nothing of it inside the launcher."""
import re
import subprocess
import unittest

from helpers import ROOT, isolated_dir
from worker_setup import HIDDEN, SERVER, TOKEN, LocalWorker, node, run_node_tests

import package_launcher


class WorkerTests(unittest.TestCase):
    def test_the_node_tests_pass(self):
        run_node_tests(self, "config")

    def test_every_node_test_file_is_run_by_a_group(self):
        named = {match for path in (ROOT / "tests").glob("test_worker*.py") for match in re.findall(r'run_node_tests\(self, "(\w+)"\)', path.read_text(encoding="utf-8"))}
        self.assertEqual(named, {path.name.removesuffix(".test.js") for path in (SERVER / "tests").glob("*.test.js")})

    def test_every_module_is_valid(self):
        for path in [*SERVER.glob("src/*.js"), *SERVER.glob("local/*.js")]:
            done = subprocess.run([node(), "--check", str(path)], capture_output=True, text=True, timeout=20, **HIDDEN)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_no_secret_and_nothing_of_another_project_is_in_the_folder(self):
        for path in SERVER.rglob("*"):
            if path.is_file() and not {"node_modules", ".wrangler"} & set(path.parts):
                text = path.read_text(encoding="utf-8")
                self.assertNotRegex(text, r"(?i)dragon|stonekeep|crackdown|account_id|api[_-]?token\s*=", path)
                self.assertNotRegex(text, r"ITO_BUG_REPORT_ADMIN_TOKEN\s*=\s*[\"'\w]", path)
                self.assertNotRegex(text, r"(?i)[a-z]:\\\\?users", path)
        self.assertFalse((SERVER / ".dev.vars").exists())
        self.assertRegex((SERVER / ".gitignore").read_text(encoding="utf-8"), r"(?m)^\.dev\.vars")

    def test_the_launcher_carries_none_of_it(self):
        shipped = [ROOT / "tools" / name for name in package_launcher.TOOLS]
        self.assertTrue({"report_flow.py", "report_history.py", "report_http.py", "report_privacy.py", "report_service.py"} <= {path.name for path in shipped})
        for path in [*shipped, *(ROOT / "launcher").rglob("*.cpp"), *(ROOT / "launcher").rglob("*.h"), ROOT / "tools/package_launcher.py"]:
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"ADMIN_TOKEN|/admin\b|wrangler|Bearer|it-takes-one-bug-reports", path)

    def test_the_local_copy_serves_the_dashboard_and_ends_when_asked(self):
        with isolated_dir("worker") as folder:
            worker = LocalWorker(folder / "reports.sqlite")
            try:
                status, page = worker.admin("", token="")
                self.assertEqual(status, 200)
                self.assertIn(b"app.js", page)
                self.assertNotIn(TOKEN.encode(), page)
            finally:
                worker.stop()
            self.assertIsNotNone(worker.process.returncode)


if __name__ == "__main__":
    unittest.main()
