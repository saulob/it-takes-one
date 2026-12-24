"""docs/CAMPAIGN_MATRIX.md against the repository: every chapter covered, and every mechanism, module, test and group named there real."""
import re
import unittest

from helpers import REAL_GAME, ROOT

CHAPTERS = ["The Shed", "The Tree", "Rose's Room", "Cuckoo Clock", "Snow Globe", "Garden", "The Attic"]
COLUMNS = ["Chapter", "Checkpoint or section", "Original mechanism", "Human", "Companion", "Progress condition", "Recovery", "Implementation", "Automated test"]
MATRIX = (ROOT / "docs" / "CAMPAIGN_MATRIX.md").read_text(encoding="utf-8")
MOD = ROOT / "mod"


def rows():
    table = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in MATRIX.splitlines() if line.startswith("|")]
    return table[0], [dict(zip(table[0], cells)) for cells in table[2:]], table[2:]


class MatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.head, cls.rows, cls.cells = rows()
        cls.sources = "\n".join(path.read_text(encoding="utf-8", errors="replace") for pattern in ("Script/**/*.as", "patches/**/*.diff", "templates/**/*")
                                for path in sorted(MOD.glob(pattern)) if path.is_file())

    def each(self, check):
        for row in self.rows:
            with self.subTest(chapter=row["Chapter"], section=row["Checkpoint or section"], implementation=row["Implementation"]):
                check(row)

    def test_every_chapter_has_its_sections_in_order_and_every_cell_is_filled(self):
        self.assertEqual(self.head, COLUMNS)
        self.assertEqual(list(dict.fromkeys(row["Chapter"] for row in self.rows)), CHAPTERS)
        for chapter in CHAPTERS:
            self.assertGreaterEqual(sum(row["Chapter"] == chapter for row in self.rows), 6, chapter)
        for cells in self.cells:
            self.assertEqual((len(cells), "" in cells), (len(COLUMNS), False), cells[:2])

    def test_every_row_names_both_characters(self):
        def check(row):
            self.assertIn("May", row["Human"])
            self.assertIn("Cody", row["Human"])
        self.each(check)

    def mechanisms(self):
        return {name for row in self.rows for name in re.findall(r"`(\w+)`", row["Original mechanism"])}

    def test_the_named_implementations_exist(self):
        def check(row):
            self.assertRegex(row["Original mechanism"], r"`\w+`")
            part = row["Implementation"].strip("`")
            self.assertTrue(list((MOD / "patches").rglob(part)) if part.endswith(".diff") else (MOD / "Script" / "ItTakesOne" / f"{part}.as").is_file(), part)
        self.each(check)

    @unittest.skipUnless((REAL_GAME / "Nuts" / "Script").is_dir(), "game not installed")
    def test_the_named_mechanisms_exist_in_the_mod_or_the_game(self):
        missing = {name for name in self.mechanisms() if not re.search(rf"\b{name}\b", self.sources)}
        for path in (REAL_GAME / "Nuts" / "Script").rglob("*.as"):
            if not missing:
                break
            text = path.read_text(encoding="utf-8", errors="replace")
            missing -= {name for name in missing if name in text and re.search(rf"\b{name}\b", text)}
        self.assertEqual(missing, set())

    def test_the_named_tests_exist_and_run_in_the_official_runner(self):
        runner = (ROOT / "tools" / "test.ps1").read_text(encoding="utf-8")

        def check(row):
            module, case = row["Automated test"].strip("`").split(".")
            self.assertRegex((ROOT / "tests" / f"{module}.py").read_text(encoding="utf-8"), rf"(?m)^class {case}\b")
            self.assertTrue(f"'{module}'" in runner, module)
        self.each(check)
        self.assertTrue("'test_companion_core'" in runner)


if __name__ == "__main__":
    unittest.main()
