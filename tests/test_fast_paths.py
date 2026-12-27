"""Check the optimized paths and their transitions back to general parsing."""
import gc
import json
import math
import random
import sys
import unittest

import bloodjson


def record(n):
    """An ASCII JSON object of exactly n bytes."""
    return '{"payload":"' + 'x' * (n - 14) + '"}'


class FastPathTests(unittest.TestCase):
    def test_name_cache_ownership_and_limit(self):
        def retained():
            return {s for s in gc.get_referents(bloodjson._native)
                    if type(s) is str and s.startswith("probe_")}

        bloodjson.clear_key_cache()
        for i in range(4096):
            bloodjson.loads(f'{{"probe_{i}": "probe_value"}}')
        keys = retained()
        self.assertTrue(keys)
        self.assertLessEqual(len(keys), 1024)
        self.assertNotIn("probe_value", keys)
        bloodjson.clear_key_cache()
        long_key = "probe_" + "x" * 59
        bloodjson.loads(json.dumps({long_key: 1, "probe_é": 2, "probe_\n": 3}))
        self.assertFalse(retained())

    def test_short_name_cache_lifetime(self):
        bloodjson.clear_key_cache()
        key = "unique_field_" + "k" * 51
        self.assertEqual(len(key), 64)
        raw = json.dumps({key: [{"list": []}]}).encode()
        a = bloodjson.loads(raw)
        b = bloodjson.loads(raw.decode())
        self.assertIs(next(iter(a)), next(iter(b)))
        a[key][0]["list"].append(1)
        self.assertEqual(b[key], [{"list": []}])
        self.assertIsNone(bloodjson.clear_key_cache())
        self.assertIsNone(bloodjson.clear_key_cache())
        c = bloodjson.loads(raw)
        self.assertIsNot(next(iter(b)), next(iter(c)))
        self.assertEqual(a[key], [{"list": [1]}])
        self.assertEqual(b, c)

    def test_name_collisions_and_eviction(self):
        # These have identical length, first four bytes and last four bytes.
        # Retain earlier results across many evictions and cache clears.
        snapshots = []
        for i in range(200):
            keys = [f"same{i:03d}_{j:02d}tail" for j in range(20)]
            expected = {name: j for j, name in enumerate(keys)}
            raw = json.dumps(expected)
            got = bloodjson.loads(raw)
            self.assertEqual(list(got.items()), list(expected.items()))
            snapshots.append((got, expected))
            if i % 37 == 0:
                bloodjson.clear_key_cache()
        for got, expected in snapshots:
            self.assertEqual(got, expected)

    def test_name_cache_boundaries(self):
        for n in (0, 1, 2, 3, 4, 7, 8, 31, 32, 63, 64, 65, 511):
            prefix = "z" * n
            for end in ("", "é", "🌍", "\x00", "\ud800"):
                key = prefix + end
                expected = {key: [[1, 2]], key + "x": n}
                for ascii_only in (True, False):
                    if end == "\ud800" and not ascii_only:
                        continue
                    data = json.dumps(expected, ensure_ascii=ascii_only)
                    self.assertEqual(bloodjson.loads(data), expected)
                    self.assertEqual(bloodjson.loads(data.encode()), expected)
        escaped = r'{"alpha": 1, "\u0061lpha": 2, "alpha": 3}'
        self.assertEqual(bloodjson.loads(escaped), {"alpha": 3})

    def test_indentation(self):
        for n in range(136):
            padding = "\r\n" + " " * n + "\t"
            doc = padding.join(("", "{", '"a"', ":", "[", "1", ",", "2", "]", "}", ""))
            self.assertEqual(bloodjson.loads(doc), {"a": [1, 2]})
            for bad in ("\0", "\v", "\f", "\x1f", "\u00a0"):
                raw = "[" + padding + bad + " " * 64 + "false]"
                with self.assertRaises(bloodjson.JSONDecodeError) as error:
                    bloodjson.loads(raw.encode())
                self.assertEqual(error.exception.pos, len(padding) + 1)

    def test_keys_and_colons(self):
        # Include every lane in the short-key scan and both quote delimiters.
        for n in range(40):
            for suffix in ("", '"', "\\", "\0", "é", "東", "🚀"):
                key = "x" * n + suffix
                pair = json.dumps(key, ensure_ascii=False) + '\t :\n "value"'
                raw = '[{' + pair + '},' + json.dumps({key: [True, "y" * 80]}, ensure_ascii=False) + ']'
                self.assertEqual(bloodjson.loads(raw.encode()), json.loads(raw))
            for bad in ('"a\x1f"', '"a\\q"', '"a"!', '"a":', '"a" "b"'):
                raw = '{"' + 'x' * n + bad[1:] + ':42,"b":"' + 'y' * 64 + '"}'
                with self.assertRaises(bloodjson.JSONDecodeError):
                    bloodjson.loads(raw)

    def test_record_boundaries_and_near_matches(self):
        for n in (63, 64, 65, 95, 96, 97, 127, 128, 129, 255, 256, 16384, 16385):
            a = record(n)
            self.assertEqual(len(a), n)
            b = a[:-3] + 'y"}'
            raw = "[" + ",".join([a, a, b, a, b, b, a]) + "]" + " " * 2048
            for data in (raw, raw.encode()):
                self.assertEqual(bloodjson.loads(data), json.loads(raw))
            # A repeated prefix must not hide a bad byte, a truncation, or
            # extra syntax after the matched closing brace.
            for end in (a[:-3] + '\0"}', a[:-1], a + "x", a + ",", a + a):
                raw = "[" + ",".join([a, a, end]) + "]" + " " * 2048
                with self.assertRaises(bloodjson.JSONDecodeError):
                    bloodjson.loads(raw)

    def test_invalid_byte_at_every_record_offset(self):
        for n in (64, 65, 96, 127, 128, 129, 257):
            item = record(n).encode()
            prefix = b"[" + item + b"," + item + b","
            for i in range(n):
                raw = prefix + item[:i] + b"\0" + item[i + 1:] + b"]" + b" " * 2048
                with self.assertRaises(bloodjson.JSONDecodeError) as error:
                    bloodjson.loads(raw)
                self.assertEqual(error.exception.pos, len(prefix) + i)

    def test_template_lifetime_and_mutability(self):
        obj = (r'{"a":1,"\u0061":2,"unicode":"𐀀","lone":"\ud800","big":'
               + str(2**127) + r',"child":[{"key":[0.0,-0.0,{},[]]}],"last":false}')
        # A duplicate member releases the first occurrence before the
        # parser builds the second. Later copies must remain independent.
        raw = ('{"first":' + obj + ',"first":null,"second":' + obj +
               ',"third":' + obj + ',"last":' + obj + '}' + ' ' * 2048)
        for data in (raw, raw.encode(), bytearray(raw.encode())):
            decoded = bloodjson.loads(data)
            expected = json.loads(raw)
            self.assertEqual(decoded, expected)
            self.assertEqual(list(decoded["second"]), list(expected["second"]))
            numbers = decoded["second"]["child"][0]["key"]
            self.assertEqual(math.copysign(1, numbers[1]), -1)
            numbers[2]["changed"] = True
            numbers[3].append(42)
            decoded["second"]["child"].append(None)
            decoded["third"]["child"][0]["key"].clear()
            self.assertEqual(decoded["last"], expected["last"])
            self.assertEqual(bloodjson.loads(raw), expected)

    def test_nested_records_and_many_templates(self):
        # Adjacent repetitions fill and overflow a bounded record table.
        entries = [{"id": i, "nested": [{"labels": ["α", "β"], "next": []}], "note": "a" * 48}
                   for i in range(400)]
        data = [v for v in entries for _ in range(3)]
        raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        got = bloodjson.loads(raw.encode())
        self.assertEqual(got, data)
        for i in range(0, len(got), 3):
            got[i]["nested"][0]["next"].append(i)
            self.assertEqual(got[i + 1:i + 3], data[i + 1:i + 3])
        # A new reference can occur inside another candidate object.
        inner = record(130)
        outer = '{"records":[' + inner + ',' + inner + '],"flag":true}'
        doc = '[' + ','.join([outer] * 16) + ']'
        got = bloodjson.loads(doc)
        self.assertEqual(got, json.loads(doc))
        self.assertEqual(len({id(item) for x in got for item in x["records"]}), 32)

    def test_repeats_respect_depth(self):
        item = record(96)
        # Root array, d inner arrays, then one object.
        for d in (12, 14, 15, 16, 17, 1022, 1023):
            raw = '[' + item + ',' + item + ',' + '[' * d + item + ']' * d + ']' + ' ' * 2048
            if d == 1023:
                with self.assertRaisesRegex(bloodjson.JSONDecodeError, "nesting"):
                    bloodjson.loads(raw.encode())
            else:
                child = bloodjson.loads(raw)[2]
                for _ in range(d):
                    child = child[0]
                self.assertEqual(child, json.loads(item))

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"), "interpreter lacks digit limit")
    def test_template_failure_cleanup(self):
        item = record(80)
        previous = sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(640)
            raw = '[' + (item + ',') * 32 + '9' * 641 + ']'
            with self.assertRaises(ValueError):
                bloodjson.loads(raw.encode())
            self.assertEqual(bloodjson.loads(item), json.loads(item))
        finally:
            sys.set_int_max_str_digits(previous)

    def test_pair_transitions(self):
        x, y = "-67.123456789012345", "0.90123456789123"
        pair = f"[{x},{y}]"
        prefix = f"[{pair},{pair},"
        for other in ("0", "[1,2]", "[]", "{}", '["a","b"]', "true", "[null,0]", "[-0.0,0e1]",
                      f"[{x}e-2,{y}]", f"[{x},{y}E+1]", f"[{x},  {y}]", f"[{x},{y},0]"):
            raw = prefix + other + "," + pair + "]"
            self.assertEqual(bloodjson.loads(raw), json.loads(raw))
        for bad in ("-", "01.12345678", "+2.12345678", ".12345678", "0.", "1.e9", "1.12345678e",
                    "1.12345678e+", "1.12345678-", "1.12345678 9", "0x12345678", "NaN", "0.1234a567"):
            for other in (f"[{bad},{y}]", f"[{x},{bad}]"):
                with self.assertRaises(bloodjson.JSONDecodeError):
                    bloodjson.loads(prefix + other + "," + pair + "]")
        raw = prefix + pair + "," + pair + "]"
        for i in range(len(prefix), len(prefix + pair)):
            for bad in (b"\x00", b"!", b"\v"):
                with self.assertRaises(bloodjson.JSONDecodeError):
                    bloodjson.loads(raw[:i].encode() + bad + raw[i + 1:].encode())
            with self.assertRaises(UnicodeDecodeError):
                bloodjson.loads(raw[:i].encode() + b"\xff" + raw[i + 1:].encode())

    def test_pair_rounding(self):
        rng = random.Random(8259)

        def component(n):
            return f"{rng.choice(['', '-'])}{rng.randrange(1000)}.{rng.randrange(10**n):0{n}d}"

        pairs = [f"[{component(n)},{component(m)}]" for n in range(1, 20)
                 for m in range(1, 20) for _ in range(8)]
        for raw in ("[" + ",".join(pairs) + "]", "[" + ",".join(reversed(pairs)) + "]"):
            values = bloodjson.loads(raw.encode())
            self.assertEqual([[v.hex() for v in pair] for pair in values],
                             [[v.hex() for v in pair] for pair in json.loads(raw)])


if __name__ == "__main__":
    unittest.main()
