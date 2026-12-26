"""Offline regression tests for snapshot comparisons."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

from scraper.amzrank import diff_rows, load_prev_snapshot, save_snapshot


def row(rank, asin):
    return dict(rank=rank, asin=asin, price=10, title=asin, rating=4, reviews=5)


class SnapshotTests(unittest.TestCase):
    def test_different_coverage_and_missing_ranks(self):
        before = [row(1, "old"), row(2, "B"), row(4, "D")]
        now = [row(1, "new"), row(3, "C"), row(4, "D"), row(5, "E")]
        status = {r["asin"]: r["status"] for r in diff_rows(before, now)}
        self.assertEqual(status, {"old": "已掉榜", "new": "新入榜", "C": "基准未覆盖",
                                  "D": "持平", "E": "基准未覆盖"})
        self.assertEqual(diff_rows(before, []), [])

    def test_shared_item_can_move_beyond_previous_coverage(self):
        change, = diff_rows([row(1, "A")], [row(20, "A")])
        self.assertEqual(change["rank_delta"], -19)

    def test_two_runs_in_one_minute_keep_the_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = (Path(tmp), "us", "bestsellers", "demo")
            stamp = dt.datetime(2026, 9, 3, 10, 20, 5)
            first = save_snapshot(*args, [row(1, "A")], stamp)
            second = save_snapshot(*args, [row(1, "B")], stamp.replace(second=30))
            self.assertNotEqual(first, second)
            self.assertEqual(load_prev_snapshot(*args, exclude=second)["rows"], [row(1, "A")])
