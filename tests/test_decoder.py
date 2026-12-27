import io
import json
import math
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor

import bloodjson


class DecoderTests(unittest.TestCase):
    def test_all_values(self):
        doc = '{"a":[-1,true,false,null,[],{},{"z":2.0}],"x":"yes"}'
        expected = json.loads(doc)
        for data in (doc, doc.encode(), bytearray(doc.encode()), memoryview(doc.encode())):
            with self.subTest(type=type(data)):
                got = bloodjson.loads(data)
                self.assertEqual(got, expected)
                self.assertIs(type(got), dict)
                self.assertIs(type(got["a"]), list)
                self.assertIs(type(got["a"][0]), int)
                self.assertIs(got["a"][1], True)
                self.assertIs(got["a"][2], False)
                self.assertIsNone(got["a"][3])
                self.assertIs(type(got["a"][-1]["z"]), float)
        self.assertEqual(bloodjson.load(io.StringIO(doc)), expected)
        self.assertEqual(bloodjson.load(io.BytesIO(doc.encode())), expected)
        self.assertEqual(bloodjson.loads(memoryview(b"[!0!]")[::2]), [0])

    def test_independent_values(self):
        payload = bytearray(b'[{"a":["one"]},{"a":["one"]}]')
        first = bloodjson.loads(payload)
        second = bloodjson.loads(payload)
        first[0]["a"].append("two")
        payload.clear()
        self.assertEqual(second, [{"a": ["one"]}, {"a": ["one"]}])
        self.assertEqual(first[1], second[1])

    def test_input_types(self):
        for obj in (None, 0, True, {}, [], object(), io.BytesIO()):
            with self.assertRaises(TypeError):
                bloodjson.loads(obj)
        with self.assertRaises(UnicodeEncodeError):
            bloodjson.loads('"\ud800"')

    def test_top_level_values(self):
        for text in ['""', 'null', 'true', 'false', '-0', '0.0', '""', '[]', '{}', '"€"']:
            with self.subTest(text=text):
                value = bloodjson.loads("\t\r\n " + text + "\n \t\r")
                self.assertEqual(value, json.loads(text))
                self.assertIs(type(value), type(json.loads(text)))

    def test_json_syntax(self):
        cases = [
            "", " \t\r\n", "[]{}", "null true", "true!", "True", "Null", "FALSE",
            "fnull", "ftrue", "alse", "flase", "tru", "fals", "nul", "undefined",
            "{", "[", "]", "}", "[}", "{]", "{'a':2}", "{a:2}", '{"x" 0}',
            '[,]', '[1 2]', '[1,]', '[1,,2]', '{"x":}', '{"x":0,}', '{"a":1 "b":2}',
            '/*hello*/[]', '//x\n1', '\v1', '1\f', '1\0', '\ufeff{}', '\u00a0{}',
            '"abc', '"\\', r'"\q"', r'"\x00"', r'"\u01Z9"', r'"\u1"',
            "+1", "00", "01", "-01", "-", "--1", ".1", "-.1", "0.", "0.e5",
            "1e", "1E+", "1E-", "1e--1", "0xff", "NaN", "-NaN", "Infinity", "-Infinity",
        ]
        for text in cases:
            with self.subTest(text=repr(text)), self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(text)

    def test_controls_and_escapes(self):
        for c in range(32):
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads('"a' + chr(c) + '"')
            self.assertEqual(bloodjson.loads(f'"\\u{c:04x}"'), chr(c))
        self.assertEqual(bloodjson.loads(r'"\"\\\/\b\f\n\r\t"'), '"\\/\b\f\n\r\t')
        self.assertEqual(bloodjson.loads(r'{"\u0000":"\u0000"}'), {"\0": "\0"})

    def test_utf8_and_surrogates(self):
        strings = [
            r'"\u00f6 \u03BB \u20AC \ud83D\uDE00"', r'"\ud800\udc00\udbff\udfff"',
            r'"\uD800"', r'"\uDFFF"', r'"\ud800\ud800\udc00\udc00"',
            r'"\uDD1E\uD834"', r'"\uD800\u0061\uDFFF"', r'{"\uDEAD":"\uDEAD\n"}',
            r'"\u2028\u2029"', '"A\u007f\u0080\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff"',
            '"é良🧪"', '["é", "é", "א", "新年快乐"]', '"\ufeff"',
        ]
        for text in strings:
            with self.subTest(text=repr(text)):
                self.assertEqual(bloodjson.loads(text.encode()), json.loads(text))
        for value in ("🕊" * 4096, "é" * 1024, "a" * 3000 + "🐧", "\ud800" * 100):
            raw = json.dumps(value, ensure_ascii=True)
            self.assertEqual(bloodjson.loads(raw), value)

    def test_long_string_offsets(self):
        # The converter visits nested values before their keys. Some keys
        # point backward in UTF-8 byte order, and some values have escapes.
        k = "Ä🐍字" * 40
        outer = "🎇" * 128
        inner = "😀ß¡" * 37
        for n in [0, 1, 63, 64, 65, 127, 128, 129, 513]:
            item = {k: [inner, "水" * n, {outer: inner}, "a\b", "Ω" * n]}
            payload = ["☂", "\n", item, "ð" * n, item, "🚨" * 500, "尾" * n]
            raw = json.dumps(payload, ensure_ascii=False)
            self.assertEqual(bloodjson.loads(raw), payload)
            self.assertEqual(bloodjson.loads(raw.encode()), payload)

    def test_utf8_failures(self):
        # Raw UTF-8 cannot carry overlong sequences, unpaired continuation
        # bytes, encoded surrogate code points or values above U+10FFFF.
        bad = [b'\x80', b'\xbf', b'\xc0\x80', b'\xc1\xbf', b'\xc2', b'\xe0\x9f\xbf',
               b'\xed\xa0\x80', b'\xed\xbf\xbf', b'\xf0\x8f\xbf\xbf', b'\xf4\x90\x80\x80',
               b'\xf5\x80\x80\x80', b'\xf8\x80\x80\x80\x80', b'\xff']
        for b in bad:
            for pos in (0, 14, 15, 30, 31, 32, 62, 63, 64, 127, 4096):
                with self.subTest(data=b, pos=pos), self.assertRaises(UnicodeDecodeError):
                    bloodjson.loads(b'"' + b'a' * pos + b + b'a' * 65 + b'"')

    def test_string_block_edges(self):
        # Every SIMD lane and the scalar tail. Vary non-ASCII bytes on either
        # side of a quote so a missed high bit cannot produce an invalid str.
        for n in range(148):
            for x in ("", "\0", "\n", "♥", '"', "\\", "Å", "🎉", "\uffff"):
                value = ["x" * n + x, "y" * n, x + "xy", {x: x}]
                raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                self.assertEqual(bloodjson.loads(raw.encode()), value)
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(b'"' + b"x" * n + b"\x00" + b'x' * 65 + b'"')

    def test_duplicate_keys_and_cache_replacement(self):
        # A duplicate drops a nested dict that may have supplied a cached key.
        doc = r'[{"a":{"x":0},"b":2,"\u0061":3,"x":4},{"x":5,"\u0078":6}]'
        obj = bloodjson.loads(doc)
        self.assertEqual(obj, json.loads(doc))
        self.assertEqual(list(obj[0]), ["a", "b", "x"])
        cases = [{f"same{i:04d}tail": i, "é": i, "": i + 1} for i in range(200)]
        self.assertEqual(bloodjson.loads(json.dumps(cases)), cases)

    def test_integers(self):
        limits = (2**31, 2**53, 2**63, 2**64, 10**19, 10**20, 10**100, 10**620)
        values = [sign * (n + k) for n in limits for k in (-1, 0, 1) for sign in (-1, 1)]
        result = bloodjson.loads(json.dumps(values))
        self.assertEqual(result, values)
        self.assertTrue(all(type(v) is int for v in result))

    def test_adjacent_literals(self):
        prefix = "[true,false,null,"
        for end in ("true", "false", "null", " 1", "[]", "{}", '"ok"', "[true,false]"):
            raw = prefix + end + ",null, false,true]"
            self.assertEqual(bloodjson.loads(raw), json.loads(raw))
        for end in ("", ",", "alse", "ftrue", "nulltrue", "tru", "trUE", "false,", "nulf"):
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(prefix + end + "]")

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"), "interpreter lacks digit limit")
    def test_interpreter_digit_limit_and_cleanup(self):
        previous = sys.get_int_max_str_digits()
        try:
            sys.set_int_max_str_digits(640)
            for prefix, suffix in (("[1,", "]"), ('{"a":[{"b":', "}]}"), ("[" * 70, "]" * 70)):
                with self.assertRaises(ValueError):
                    bloodjson.loads(prefix + "7" * 641 + suffix)
                self.assertEqual(bloodjson.loads(prefix + "7" + suffix), json.loads(prefix + "7" + suffix))
        finally:
            sys.set_int_max_str_digits(previous)

    def test_exact_float_rounding(self):
        cases = [
            "-0.0", "-0E123", "0e-500", "1.001", "-12.012", "1e+7", "0.1",
            "5e-324", "2.4703282292062327e-324", "2.4703282292062328e-324",
            "2.2250738585072014e-308", "2.2250738585072011e-308",
            "1.7976931348623157e308", "1.7976931348623158e308", "1.7976931348623159e308",
            "900719925474099.2", "900719925474099.3", "9007199254740993.0", "9007199254740995.0",
            "1.00000000000000011102230246251565404236316680908203125",
            "1.00000000000000011102230246251565404236316680908203126",
            "-1e99999", "-1e-99999", "1e" + "9" * 900, "0." + "0" * 3000 + "1e3001",
            "1" + "0" * 3000 + "e-3000",
        ]
        for text in cases:
            with self.subTest(text=text[:80]):
                x = bloodjson.loads(text)
                self.assertIs(type(x), float)
                self.assertEqual(x.hex(), json.loads(text).hex())
        self.assertTrue(math.isinf(bloodjson.loads("1e999")))

    def test_location_is_in_characters(self):
        text = '{\n "café🐧": [1,\n  ]}'
        for data in (text, text.encode(), bytearray(text.encode())):
            with self.assertRaises(json.JSONDecodeError) as caught:
                bloodjson.loads(data)
            e = caught.exception
            self.assertEqual(e.doc, text)
            self.assertEqual(e.pos, text.index("]"))
            self.assertEqual((e.lineno, e.colno), (3, 3))

    def test_nesting_and_limit(self):
        for start, end, key in (("[", "]", 0), ('{"x":', "}", "x")):
            for depth in (31, 32, 33, 64, 65, 500, 1024):
                value = bloodjson.loads(start * depth + "42" + end * depth)
                for _ in range(depth):
                    value = value[key]
                self.assertEqual(value, 42)
            with self.assertRaisesRegex(bloodjson.JSONDecodeError, "nesting"):
                bloodjson.loads(start * 1025 + "42" + end * 1025)
        with self.assertRaises(bloodjson.JSONDecodeError):
            bloodjson.loads(b"[" * 100000)

    def test_threaded_calls(self):
        def decode(i):
            data = [dict(name=f"Δ-{i}", values=[i, 2**70, -0.0, None])] * 8
            return bloodjson.loads(json.dumps(data)) == data

        with ThreadPoolExecutor(max_workers=6) as workers:
            self.assertTrue(all(workers.map(decode, range(200))))


if __name__ == "__main__":
    unittest.main()
