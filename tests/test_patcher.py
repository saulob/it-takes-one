import unittest

from helpers import patcher

ORIGINAL = "a\nb\nc\nd\ne\nf\ng\nh\n"


class PatcherTests(unittest.TestCase):
    def test_round_trip(self):
        patched = ORIGINAL.replace("d\n", "d\nnew\n")
        diff = patcher.make_diff(ORIGINAL, patched, "x.as")
        self.assertEqual(patcher.apply(ORIGINAL, diff), patched)

    def test_context_mismatch_is_refused(self):
        diff = patcher.make_diff(ORIGINAL, ORIGINAL.replace("d\n", "d\nnew\n"), "x.as")
        with self.assertRaises(patcher.PatchError):
            patcher.apply(ORIGINAL.replace("c\n", "C\n"), diff)

    def test_moved_original_is_refused(self):
        diff = patcher.make_diff(ORIGINAL, ORIGINAL.replace("d\n", "d\nnew\n"), "x.as")
        with self.assertRaises(patcher.PatchError):
            patcher.apply("extra\n" + ORIGINAL, diff)

    def test_applying_twice_is_refused(self):
        patched = ORIGINAL.replace("d\n", "d\nnew\n")
        diff = patcher.make_diff(ORIGINAL, patched, "x.as")
        with self.assertRaises(patcher.PatchError):
            patcher.apply(patched, diff)

    def test_crlf_is_preserved(self):
        text, newline = patcher.decode_script(b"a\r\nb\r\n")
        self.assertEqual((text, newline), ("a\nb\n", "\r\n"))
        self.assertEqual(patcher.encode_script(text, newline), b"a\r\nb\r\n")

    def test_missing_final_newline(self):
        original = "a\nb\nc"
        patched = "a\nb\nc\nd"
        diff = patcher.make_diff(original, patched, "x.as")
        self.assertIn("\\ No newline at end of file", diff)
        self.assertEqual(patcher.apply(original, diff), patched)

    def test_bad_header_count(self):
        with self.assertRaises(patcher.PatchError):
            patcher.parse("@@ -1,3 +1,3 @@\n a\n")

    def test_extension_only(self):
        extended = patcher.make_diff("if (A && B)\n", "if ((A && B) || C)\n", "x.as")
        self.assertEqual(patcher.is_extension_only(extended), [])
        dropped = patcher.make_diff("x = 1;\ny = 2;\n", "x = 1;\n", "x.as")
        self.assertEqual(patcher.is_extension_only(dropped), ["y = 2;"])


if __name__ == "__main__":
    unittest.main()
