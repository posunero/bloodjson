"""Regression tests for the untimed equality check and paired summaries."""
import json
from pathlib import Path
import tempfile
import unittest

from bench import same
from replicates import collect, compare


class ReportingTests(unittest.TestCase):
    def test_deep_comparisons(self):
        left, right, wrong = -0.0, -0.0, 0.0
        for _ in range(512):
            left, right, wrong = {"k": [left]}, {"k": [right]}, {"k": [wrong]}
        self.assertTrue(same(left, right))
        self.assertFalse(same(left, wrong))

    def test_order_types_and_siblings(self):
        self.assertFalse(same({"x": 1, "y": 2}, {"y": 2, "x": 1}))
        self.assertFalse(same([[], [1], 2], [[], [1], 2.0]))
        self.assertFalse(same({"k": [{}], "v": 1}, {"k": [{}], "v": True}))
        self.assertFalse(same([[], []], [[]]))
        self.assertTrue(same([[], None, {"x": -0.0}], [[], None, {"x": -0.0}]))

    def test_median_of_paired_ratios(self):
        runs = []
        for ours, other in [(1, 4), (5, 3), (10, 20)]:
            times = {"bloodjson": {"median_ns": ours}, "other": {"median_ns": other}}
            runs.append([dict(workload="test", input="bytes", times=times)])
        [(case, times, ratio, wins)] = compare(runs, "other")
        self.assertEqual(case, ("test", "bytes"))
        self.assertEqual(times, {"bloodjson": 5e-6, "other": 4e-6})
        self.assertEqual((ratio, wins), (2, 2))

    def test_reject_inconsistent_reports(self):
        env = dict(python="3.12.14", versions={"bloodjson": "0.2.0"}, repeat=3)
        timing = dict(exact=True, median_ns=2, samples_ns=[1, 2, 3], loops=1)
        row = dict(workload="test", input="bytes", bytes=2, sha256="a",
                   times={"bloodjson": timing})
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.json", Path(tmp) / "b.json"
            a.write_text(json.dumps(dict(environment=env, results=[row])))
            self.assertEqual(len(collect([a])["3.12.14"]), 1)
            with self.assertRaises(ValueError):
                collect([a, a])
            for obj, key, value in [
                (row, "sha256", "b"), (timing, "median_ns", 1),
                (timing, "exact", False), (timing, "loops", 0),
                (env, "repeat", 4), (env["versions"], "bloodjson", "0.1.0"),
            ]:
                original = obj[key]
                obj[key] = value
                b.write_text(json.dumps(dict(environment=env, results=[row])))
                with self.subTest(field=key), self.assertRaises(ValueError):
                    collect([a, b])
                obj[key] = original


if __name__ == "__main__":
    unittest.main()
