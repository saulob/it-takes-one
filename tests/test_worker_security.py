"""The security tests of the bug report service, run by Node.js on this PC."""
import unittest

from worker_setup import run_node_tests


class WorkerSecurityTests(unittest.TestCase):
    def test_the_node_tests_pass(self):
        run_node_tests(self, "security")


if __name__ == "__main__":
    unittest.main()
