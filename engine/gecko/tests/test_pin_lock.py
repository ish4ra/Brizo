"""The parts of the PIN lock that need no browser: what is stored, and how wrong PINs are counted
(tests/lock/*.test.mjs). feature_checks.py tries the lock itself in the running browser."""
import unittest

from node_tests import NodeTests


class PinLock(NodeTests):
    def test_what_is_stored(self):
        self.run_file("lock", "pin.test.mjs")

    def test_wrong_pins_and_waits(self):
        self.run_file("lock", "guard.test.mjs")

    def test_time_without_use(self):
        self.run_file("lock", "idle.test.mjs", at_least=7)

    def test_copies_of_a_profile(self):
        self.run_file("lock", "file.test.mjs", at_least=3)


if __name__ == "__main__":
    unittest.main()
