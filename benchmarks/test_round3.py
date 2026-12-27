"""Independent checks for paired results and the extra full-decode workloads."""
import hashlib
import json
from pathlib import Path
import random
import tempfile
import unittest
import zipfile

from isolated import analyze
from report_round3 import ARCHIVES, MATRIX, paired, read, read_native, results, summary, unpack
from rotating import WORKLOADS, make_batch, measure_batch


class RoundThreeTests(unittest.TestCase):
    def test_complete_recorded_comparisons(self):
        expected = {"public": (6, 5), "orjson": (8, 5), "holdout": (38, 5),
                    "full": (36, 3), "fresh": (5, 3), "rotating": (5, 3),
                    "gc": (5, 3), "projection": (12, 3), "first": (4, 1),
                    "native": (18, 3), "native-extra": (34, 5)}
        expected.update({name: (4, 3) for name in MATRIX})
        with results(ARCHIVES) as root:
            for name, (cases, runs) in expected.items():
                with self.subTest(suite=name):
                    rows = read(root, name)
                    self.assertEqual(len(rows), cases)
                    for row in rows:
                        self.assertTrue(row["samples"])
                        self.assertEqual({len(v) for v in row["samples"].values()}, {runs})
            pairs, medians = analyze(root)
            self.assertEqual(len(pairs), 10)
            self.assertEqual(len(medians["bloodjson"]), 36)
            self.assertEqual(len(medians["json"]), 36)
            memory = json.loads((root / "footprint.json").read_text())
            self.assertEqual(len(memory["results"]), 3)
            for row in memory["results"]:
                self.assertEqual(len(row["samples"]), 6)
                self.assertEqual({len(v) for v in row["samples"].values()}, {5})

    def test_pair_before_taking_medians(self):
        def trial(a, b):
            times = {name: {"median_ns": n} for name, n in [("bloodjson", a), ("other", b)]}
            return [dict(workload="one", input="bytes", times=times)]
        rows = list(paired([trial(2, 4), trial(5, 1), trial(100, 200)], "bloodjson"))
        self.assertEqual(rows[0]["ratio"]["other"], 2)
        self.assertEqual(rows[0]["ns"], {"bloodjson": 5, "other": 4})
        self.assertEqual(summary(rows, "other"), (2, 1, 1))
        self.assertEqual(summary([*rows, {"ratio": {"other": 0.5}}], "other"), (1, 1, 2))

    def test_rotating_documents_are_distinct_and_deterministic(self):
        for workload in WORKLOADS:
            with self.subTest(workload=workload):
                docs = make_batch(workload, 69181, 64)
                self.assertEqual(len(set(docs)), 64)
                self.assertEqual(docs, make_batch(workload, 69181, 64))
                self.assertNotEqual(docs, make_batch(workload, 157, 64))
                for data in docs:
                    self.assertIsInstance(data, bytes)
                    json.loads(data)

    def test_rotating_checks_every_result_and_rejects_partial_conversion(self):
        docs = [b'{"id":0}', b'{"id":1}', b'{"id":2}']

        def wrong(raw):
            return {"id": False}

        for enabled in (True, False):
            report = measure_batch({"json": json.loads, "wrong": wrong}, docs, 2, 0.0001,
                                   random.Random(0), enabled)
            self.assertEqual(report["wrong"]["mismatches"], 3)
            self.assertFalse(report["wrong"]["exact"])
            self.assertTrue(report["json"]["exact"])
        with self.assertRaises(ValueError):
            measure_batch({"bloodjson": wrong}, docs, 1, 0.0001, random.Random(0), False)

    def test_archive_round_trip_and_unsafe_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            archive = source / "runs.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("public/8259.json", b"{}")
            with results(source) as folder:
                self.assertEqual((folder / "public/8259.json").read_bytes(), b"{}")
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../outside.json", b"{}")
            with self.assertRaises(ValueError):
                unpack(source, source / "out")

    def test_timing_archive_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path = folder / "one.zip"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("public/1.json", b"{}")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            (folder / "SHA256SUMS.txt").write_text(f"{digest}  one.zip\n")
            unpack(folder, folder / "good")
            path.write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "checksums"):
                unpack(folder, folder / "bad")

    def test_native_runs_are_paired_and_inputs_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)

            def report(label, seed, elapsed, digest="same"):
                case = dict(workload="number", bytes=123, sha256=digest, loops=9,
                            samples_ns=[elapsed] * 13, median_ns=elapsed)
                (folder / f"{label}-{seed}.json").write_text(json.dumps(
                    {"cpu": 0, "results": [case]}))

            report("old", 1, 20)
            with self.assertRaisesRegex(ValueError, "one old and one new"):
                read_native(folder)
            report("new", 1, 10)
            report("old", 2, 3)
            report("new", 2, 9)
            report("old", 3, 200)
            report("new", 3, 100)
            rows = read_native(folder)
            self.assertEqual(summary(rows, "previous"), (2, 1, 1))
            report("new", 2, 9, "different")
            with self.assertRaisesRegex(ValueError, "inputs changed"):
                read_native(folder)
