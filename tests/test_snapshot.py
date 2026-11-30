import unittest
from tools.arc_snapshot import pairs

class ArcPairsTest(unittest.TestCase):
    def test_order_and_duplicate_ids(self):
        self.assertEqual(list(pairs(["b", {}, "a", {}])), ["b", "a"])
        with self.assertRaises(ValueError):
            pairs(["b", {}, "b", {}])
    def test_truncated_pair(self):
        with self.assertRaises(ValueError):
            pairs(["orphan"])
