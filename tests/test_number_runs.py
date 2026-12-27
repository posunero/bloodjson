"""Boundaries of the packed integer and numeric array readers."""
import json
import random
import unittest

import bloodjson


class NumberRuns(unittest.TestCase):
    def check(self, text):
        try:
            expected = json.loads(text)
        except ValueError:
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(text.encode())
            return
        got = bloodjson.loads(text.encode())
        self.assertEqual(got, expected)
        # Equality alone would miss 1 vs 1.0, -0.0 vs 0.0 and true vs 1.
        self.assertEqual(json.dumps(got), json.dumps(expected))

    def test_integer_widths_and_short_final_blocks(self):
        for left in ("0", "7", "42", "904", "1000", "9999", "70001", "87654321", "900000007"):
            for right in ("0", "1", "99", "444", "6666", "12345", "99999999"):
                row = "[0," + (left + "," + right + ",") * 8
                for pad in range(25):
                    self.check(row + "-0.0]" + " " * pad)

    def test_delimiter_and_digit_lanes(self):
        for sep, sign in ((",", ""), (",\t", ""), (",\n    ", "-"), (", \t\n    ", "")):
            text = "[" + sep.join([sign + "773", sign + "4002"] * 7) + "]"
            for pos in range(4, 6 + 2 * len(sep) + 8):
                for c in ('0', '1', '-', '.', '+', 'e', 'E', ',', ']', '[', '\n', '\t', ' ', '\0', '\x1f'):
                    self.check(text[:pos] + c + text[pos + 1:])

    def test_combined_runs_and_changes_of_type(self):
        rng = random.Random(12571)
        for _ in range(130):
            rows = []
            for j in range(15):
                n = rng.randrange(1, 36)
                values = [rng.randrange(10 ** rng.randrange(1, 10)) for _ in range(n)]
                if j % 3 == 2:
                    values[rng.randrange(n)] = rng.choice(
                        [None, False, -0.0, 5e-324, 2**100, "9", {}, [], [1.5], {"k": 4}]
                    )
                rows.append(values)
            text = json.dumps(rows, indent=rng.choice([None, 2, 8]), separators=(",", ":"))
            self.check(text)
            self.assertEqual(bloodjson.extract(text, (5,)), rows[5])

    def test_bad_numbers_cannot_be_skipped(self):
        for tail in ("00", "010", "1e", "1.", "-09", "+4", "-0e-", "[0,]", "[3 4]", "[,4]"):
            text = "[[1,2],[3,4],[5,6],[" + "7,23,591," * 9 + tail + ",90,55,2,4,5]]"
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(text)
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.extract(text, (0, 0))
