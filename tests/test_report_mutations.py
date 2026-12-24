"""Breaks the bug report system on purpose, in a copy, and expects its own tests to notice."""
import concurrent.futures
import os
import shutil
import subprocess
import sys
import unittest

from helpers import ROOT, isolated_dir
from worker_setup import HIDDEN, SERVER, node

SRC = f"server/{SERVER.name}/src"
# (what is broken, file, text, replacement, test that must fail)
MUTATIONS = (
    ("private data is not filtered", "tools/report_privacy.py", "        folders = self._folders(text)\n", "        return text\n", "test_report_privacy"),
    ("the description is sent unfiltered", "tools/bug_report.py", "_cut(scrubber.text(check_description(description))", "_cut((check_description(description))", "test_report_privacy"),
    ("the wrong log is sent", "tools/report_flow.py", "if source.path.name == name), None)", "if source.path.name != name), None)", "test_bug_report"),
    ("sessions are mixed", "tools/bug_report.py", "return text\n    ends = [", "return text\n    return text\n    ends = [", "test_bug_report"),
    ("what is sent is not what was previewed", "tools/report_flow.py", "self.service.file(payload,", 'self.service.file({**payload, "log_text": payload["log_text"] + "."},', "test_bug_report"),
    ("the preview hides a field", "tools/bug_report.py", 'payload["log_text"]]\n    return', '""]\n    return', "test_bug_report"),
    ("a changed draft is accepted", "tools/report_flow.py", ' or bug_report.digest(draft["payload"]) != digest', "", "test_bug_report"),
    ("a lost answer makes a second report", "tools/report_flow.py", "if self._settle(payload, keys[\"request_key\"]):", "if False:", "test_report_client.SendingTests"),
    ("sent reports are not remembered", "tools/report_history.py", 'if row["ticket"] != report["ticket"]] + [report]', 'if row["ticket"] != report["ticket"]]', "test_report_history"),
    ("the answer is not kept", "tools/report_flow.py", "feedback=answer, unseen=False", "unseen=False", "test_report_feedback"),
    ("the crash report is sent without being asked", "tools/bug_report.py", "if attach and source.dump is not None:", "if source.dump is not None:", "test_report_crash"),
    ("a changed crash report is sent", "tools/report_flow.py", 'if len(data) != dump["bytes"] or hashlib.sha256(data).hexdigest() != dump["sha256"]:', "if False:", "test_report_crash"),
    ("another F5 report is taken", "tools/report_flow.py", "if report.id == f5 and report.session == name)", "if report.id == f5)", "test_report_f5"),
    ("the dashboard asks no token", f"{SRC}/admin.js", "if (!tokenMatches(", "if (false && !tokenMatches(", "test_worker_admin"),
    ("any receipt opens a report", f"{SRC}/reports.js", "return row && digestsMatch(row.receipt_hash, hash) ? row : null;", "return row ?? null;", "test_worker_security"),
    ("old reports are never removed", f"{SRC}/reports.js", "OFFSET ?)`, REPORT.kept);", "OFFSET ?)`, REPORT.kept * 10);", "test_worker_storage"),
    ("a repeated request files again", f"{SRC}/service.js", "      if (before) {", "      if (false) {", "test_worker_api"),
    ("the service drops the answer", f"{SRC}/service.js", "const { state, code } = this.reports.answer(feedback, this.host.now());", "const { state, code } = { state: this.reports.statuses([feedback.claim])[0] };",
     "test_worker_api"),
    ("an unfinished crash report counts as whole", f"{SRC}/reports.js", "if (this.dumpStored(ticket) !== dump.bytes) return false;", "", "test_worker_api"),
    ("a deleted report leaves its crash report", f"{SRC}/reports.js", "    this.trimDumps(now);\n  }\n\n  trimDumps", "  }\n\n  trimDumps", "test_worker_storage"),
)
WORKERS = 2


class MutationTests(unittest.TestCase):
    maxDiff = None

    def copy(self, base, number):
        root = base / f"copy{number}"
        shutil.copytree(ROOT / "config", root / "config", ignore=shutil.ignore_patterns("local.json"))
        (base / f"temp{number}").mkdir()
        for folder in ("tools", "tests"):
            shutil.copytree(ROOT / folder, root / folder, ignore=lambda path, names: [name for name in names if not name.endswith(".py")])
        shutil.copytree(SERVER, root / "server" / SERVER.name, ignore=shutil.ignore_patterns("node_modules", ".wrangler"))
        return root

    @staticmethod
    def run_tests(root, name):
        temp = str(root.with_name(root.name.replace("copy", "temp")))
        done = subprocess.run([sys.executable, "-I", "-B", "-u", str(root / "tests/run.py"), name], cwd=root, env={**os.environ, "TEMP": temp, "TMP": temp, "TMPDIR": temp}, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=30, stdin=subprocess.DEVNULL, **HIDDEN)
        return done.returncode, done.stdout + done.stderr

    def survivors(self, root, mutations):
        found = []
        for test in dict.fromkeys(test for *_change, test in mutations):
            code, output = self.run_tests(root, test)
            if code or "skipped=" in output:
                return [f"{test} does not pass in the unbroken copy\n{output[-1500:]}"]
        for title, file, old, new, test in mutations:
            path = root / file
            good = path.read_text(encoding="utf-8")
            if good.count(old) != 1:
                found.append(f"{title}: its text is there {good.count(old)} times in {file}")
                continue
            path.write_text(good.replace(old, new), encoding="utf-8", newline="\n")
            code, output = self.run_tests(root, test)
            path.write_text(good, encoding="utf-8", newline="\n")
            if code == 0 or "Error: Failed to import" in output or "SyntaxError" in output:
                found.append(f"{title}: {test} did not notice\n{output[-600:]}")
        return found

    def test_every_break_is_noticed(self):
        node()
        with isolated_dir("mutations") as base, concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            work = [pool.submit(self.survivors, self.copy(base, number), MUTATIONS[number::WORKERS]) for number in range(WORKERS)]
            self.assertEqual([problem for job in work for problem in job.result()], [])


if __name__ == "__main__":
    unittest.main()
