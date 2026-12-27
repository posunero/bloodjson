"""Adversarial transitions between optimized and general decoder paths."""
import json
import random
import unittest

import bloodjson


class DecodingTests(unittest.TestCase):
    def test_name_equality_checks_every_byte(self):
        # Longer names can match all sampled bytes while differing elsewhere.
        # Pollute the cache between calls, and keep snapshots across eviction.
        rng = random.Random(26631)
        retained = []
        for n in range(65):
            base = "A" * n
            names = [base] + [base[:i] + "B" + base[i + 1:] for i in range(n)]
            for _ in range(3):
                rng.shuffle(names)
                for i in range(0, len(names), 32):
                    obj = {k: j for j, k in enumerate(names[i:i + 32])}
                    raw = json.dumps(obj, separators=(",", ":"))
                    decoded = bloodjson.loads(raw.encode())
                    retained.append((decoded, list(obj.items())))
            if n % 5 == 0:
                bloodjson.clear_key_cache()
        for result, expected in retained:
            self.assertEqual(list(result.items()), expected)

    def test_unicode_storage_and_escapes(self):
        # Combining the bits of individual scalar values can exceed 0x10ffff.
        # Allocation still has to use a legal four-byte maximum.
        texts = ["\u0000", "\u007f", "é", "ÿ", "Ā", "\u07ff", "ࠀ", "雪", "\uffff",
                 "\U00010000", "\U000fffff\U0010ffff", "💧", "\ud800", "\udfff"]
        for text in texts:
            for n in range(0, 67):
                padding = "x" * n
                items = [padding + text + "\t", "\n" + text + padding,
                         text + padding + text, "\x00" + padding + text + "é",
                         text + " " + ("a" * (512 - n)) + text]
                for ascii_only in [True, False]:
                    if not ascii_only and text in ("\ud800", "\udfff"):
                        continue
                    raw = json.dumps(items, ensure_ascii=ascii_only, separators=(",", ":"))
                    for data in (raw, raw.encode()):
                        result = bloodjson.loads(data)
                        self.assertEqual(result, items)
                        for s, expected in zip(result, items):
                            self.assertEqual(hash(s), hash(expected))
                            self.assertEqual(s.encode("utf-8", "surrogatepass"),
                                             expected.encode("utf-8", "surrogatepass"))

    def test_array_runs_preserve_offsets(self):
        for first, second in [("1", "-7"), ("-1.5", "0"), ("null", "false"),
                              ("true", "null"), ("false", "true")]:
            for gap in ["", " ", "\r", "\n" + " " * 64, "\r\n\t   \n\t"]:
                prefix = "[" + first + "," + gap + second + "," + gap
                good = prefix + '"end",{},[],null]'
                self.assertEqual(bloodjson.loads(good), json.loads(good))
                for bad in ("", "]", "\f1]", "\vfalse]", "\x00true]", "\x1f1]", "\xa0]"):
                    data = prefix + bad
                    with self.assertRaises(bloodjson.JSONDecodeError) as err:
                        bloodjson.loads(data.encode())
                    self.assertEqual(err.exception.pos, len(prefix))
                for bad in ("01", "-", "fals", "nulf", "1e-", "1."):
                    with self.assertRaises(bloodjson.JSONDecodeError):
                        bloodjson.loads(prefix + bad + "]")

    def test_copy_all_mutable_children_once_per_record(self):
        for positions in ((), (0,), (4,), (7,), (0, 7), (3, 4), (2, 6), tuple(range(8))):
            fields = [f'"slot{i}":{i}' for i in range(8)]
            # The last occurrence controls mutability, while the first
            # determines the member's position in the Python dictionary.
            fields += ['"x":[]', '"x":1']
            fields += [f'"slot{i}":[{{"id":{i},"items":[]}}]' for i in positions]
            item = "{" + ",".join(fields) + "}"
            data = "[" + ",".join([item] * 35) + "]"
            expected = json.loads(data)
            rows = bloodjson.loads(data)
            self.assertEqual(rows, expected)
            self.assertEqual(len({id(x) for x in rows}), len(rows))
            for j, row in enumerate(rows):
                self.assertEqual(list(row.items()), list(expected[j].items()))
                for i in positions:
                    row[f"slot{i}"][0]["items"].append(j)
            self.assertEqual(bloodjson.loads(data), expected)

    def test_integer_groups_and_decimal_rounding(self):
        rng = random.Random(456037)
        values = [2**n + delta for n in (31, 32, 53, 63, 64, 128) for delta in range(-3, 4)]
        for length in range(1, 40):
            values += [rng.randrange(10**(length - 1), 10**length) for _ in range(14)]
        for suffix in ("", ".0", ".5", ".125", "E-281", ".999999999e+241"):
            raw = "[ " + ",\r\n".join(f"{sign}{n}{suffix}" for n in values for sign in ("", "-")) + "]"
            expected = json.loads(raw)
            decoded = bloodjson.loads(raw.encode())
            self.assertEqual(len(decoded), len(expected))
            for x, y in zip(decoded, expected):
                self.assertIs(type(x), type(y))
                self.assertEqual(x.hex() if suffix else x, y.hex() if suffix else y)

    def test_repeated_short_objects_and_final_partial_window(self):
        for n in range(14, 66):
            obj = '{"text":"' + "x" * (n - len('{"text":""}')) + '"}'
            self.assertEqual(bloodjson.loads(" " * 2200 + obj), json.loads(obj))
            self.assertEqual(bloodjson.loads(" " * 2200 + "[" + obj + "]"), [json.loads(obj)])
        for mark in ("}", "\\u007d", "x" * 80):
            obj = '{"mark":"' + mark + '","payload":{}}'
            raw = "[" + ",".join([obj] * 130) + "]"
            rows = bloodjson.loads(raw.encode())
            self.assertEqual(rows, json.loads(raw))
            self.assertEqual(len({id(row["payload"]) for row in rows}), 130)
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(raw[:-1] + "," + obj[:-2] + "x}]")
