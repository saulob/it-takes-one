import unittest

from helpers import isolated_dir

import crash_report

CONTEXT = """<?xml version="1.0" encoding="UTF-8"?>
<FGenericCrashContext>
<RuntimeProperties>
<CrashType>Assert</CrashType>
<ErrorMessage>LowLevelFatalError [File:Unknown] [Line: 90]
Compiled in export /Script/Angelscript/InputButtonWidget not found; it was never registered.


</ErrorMessage>
<CommandLine> -ABSLOG=E:\\logs\\it_takes_one_001_game.log</CommandLine>
<EngineVersion>4.26.0-0+++UE4+Release-4.26</EngineVersion>
</RuntimeProperties>
</FGenericCrashContext>
"""


class CrashReportTests(unittest.TestCase):
    def test_summary_keeps_the_fatal_error_text(self):
        with isolated_dir("crash") as root:
            folder = root / "Crashes" / "UE4CC-test_0000"
            folder.mkdir(parents=True)
            (folder / crash_report.CONTEXT).write_text(CONTEXT, encoding="utf-8")
            summary = crash_report.summarize(folder)
            self.assertEqual(summary["CrashType"], "Assert")
            self.assertIn("InputButtonWidget not found", summary["ErrorMessage"])
            self.assertIn("-ABSLOG=", summary["CommandLine"])
            self.assertEqual(crash_report.format_lines(folder, summary)[0], f"[crash] {folder}")

    def test_only_new_folders_are_reported(self):
        with isolated_dir("crash") as root:
            crashes = root / "Crashes"
            for name in ("old", "new"):
                (crashes / name).mkdir(parents=True)
                (crashes / name / crash_report.CONTEXT).write_text(CONTEXT, encoding="utf-8")
            self.assertEqual([p.name for p in crash_report.new_folders(crashes, {"old"})], ["new"])
            self.assertEqual(crash_report.new_folders(root / "missing", set()), [])

    def test_folder_without_context_is_ignored(self):
        with isolated_dir("crash") as root:
            (root / "empty").mkdir()
            self.assertEqual(crash_report.summarize(root / "empty"), {})


if __name__ == "__main__":
    unittest.main()
