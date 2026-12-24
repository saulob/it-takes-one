"""The storage tests of the bug report service, run by Node.js on this PC."""
import unittest

from worker_setup import run_node_tests


class WorkerStorageTests(unittest.TestCase):
    def test_the_node_tests_pass(self):
        run_node_tests(self, "storage")


if __name__ == "__main__":
    unittest.main()
