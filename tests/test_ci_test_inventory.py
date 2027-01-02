import unittest
from scripts.ci_test_inventory import require_baseline


class TestCIInventory(unittest.TestCase):
    def test_additions_allowed(self):
        require_baseline(["a", "b"], ["a"])

    def test_removed_test_rejected_even_with_replacement(self):
        with self.assertRaisesRegex(ValueError, "lost 1"):
            require_baseline(["b", "c"], ["a", "b"])

    def test_invalid_baseline_rejected(self):
        for baseline in ([], ["b", "a"], ["a", "a"], [1]):
            with self.subTest(baseline=baseline), self.assertRaises(ValueError):
                require_baseline(["a"], baseline)
