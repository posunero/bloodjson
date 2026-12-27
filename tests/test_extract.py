"""Selecting a field changes allocation, never the JSON acceptance rules."""
import json
from pathlib import Path
import random
import struct
import sys
import unittest
import zipfile

import bloodjson


def lookup(value, path):
    for step in path:
        value = value[step]
    return value


class ExtractTests(unittest.TestCase):
    def test_whole_corpus_before_missing_lookup(self):
        # A huge index cannot match any of the documents. A path error
        # is only appropriate after accepting the complete input.
        suite = Path(__file__).with_name("data") / "JSONTestSuite.zip"
        with zipfile.ZipFile(suite) as corpus:
            for name in corpus.namelist():
                data = corpus.read(name)
                with self.subTest(file=name):
                    try:
                        bloodjson.loads(data)
                    except ValueError as exc:
                        with self.assertRaises(type(exc)) as got:
                            bloodjson.extract(data, (2**64 - 1,))
                        self.assertEqual(str(got.exception), str(exc))
                    else:
                        with self.assertRaises(LookupError):
                            bloodjson.extract(data, (2**64 - 1,))

    def assert_exact(self, actual, expected):
        self.assertIs(type(actual), type(expected))
        if type(expected) is dict:
            self.assertEqual(list(actual), list(expected))
            for key in expected:
                self.assert_exact(actual[key], expected[key])
        elif type(expected) is list:
            self.assertEqual(len(actual), len(expected))
            for left, right in zip(actual, expected):
                self.assert_exact(left, right)
        elif type(expected) is float:
            self.assertEqual(actual.hex(), expected.hex())
        else:
            self.assertEqual(actual, expected)

    def test_scalar_and_container_results(self):
        raw = (r'{"ad":[],"a\u0064":{"":[-0.0,1,1.0,1e999,-2e-999,null,true,false,'
               r'9223372036854775808,{},[],{"b":1,"a":[2],"b":3}]},'
               r'"a/b":{"0":"zero"},"é":{"\u0000":"🛠"},"\ud800":"\udfff",'
               r'"\ud83e\udd16":"\ud83d\ude00","dead":{},"dead":null}')
        expected = json.loads(raw)
        paths = [(), ("ad",), ("ad", ""), ("a/b", "0"), ("é", "\0"),
                 ("\ud800",), ("🤖",), ("dead",), ("ad", "", 11, "a", 0)]
        paths += [("ad", "", i) for i in range(len(expected["ad"][""]))]
        for data in (raw, raw.encode(), bytearray(raw.encode()), memoryview(raw.encode())):
            for path in paths:
                target = lookup(expected, path)
                self.assert_exact(bloodjson.extract(data, path), target)
                self.assert_exact(bloodjson.extract(data, list(path)), target)

    def test_path_bounds_and_types(self):
        raw = b'{"x":[{},1],"empty":[],"0":0}'
        for path in [("missing",), (0,), ("x", "0"), ("x", 2), ("x", 1, "name"),
                     ("x", 2**64 - 1), ("x", 2**500), ("empty", 0)]:
            with self.assertRaises(LookupError):
                bloodjson.extract(raw, path)
        for path in ("x", 0, None, b"x", {}, [True], [1.0], [None], [b"x"]):
            with self.assertRaises(TypeError):
                bloodjson.extract(raw, path)
        with self.assertRaises(ValueError):
            bloodjson.extract(raw, ["x", -1])
        with self.assertRaises(TypeError):
            bloodjson.extract(object(), ["x"])
        with self.assertRaises(bloodjson.JSONDecodeError):
            bloodjson.extract(b"[", [2**500])

    def test_unselected_syntax_and_encoding(self):
        bad = [
            b'{"bad":01,"ok":2}', b'{"ok":1}{}', b'{"ok":1,}',
            b'{"ok":1,"bad":"\\u12F!"}', b'{"ok":1,"bad":"\x00"}',
            b'{"ok":1,"bad":NaN}', b'{"ok":1,"bad":1.e5}',
            b'{"ok":1,"bad":[true, false, nuzz]}', b'{"ok":1,"bad":1e+}',
            b'{"ok":1,"bad":"\xed\xa0\x80"}', b'{"ok":1,"bad":"\xf4\x90\x80\x80"}',
            '{"ok":"é","🚲":[0, 2, \t ]}', '{"ok":1,"x":"\ud800"}',
        ]
        for data in bad:
            with self.assertRaises(ValueError) as err:
                bloodjson.loads(data)
            for key in ("ok", "missing"):
                with self.assertRaises(type(err.exception)) as got:
                    bloodjson.extract(data, (key,))
                self.assertEqual(str(got.exception), str(err.exception))

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"), "interpreter lacks digit limit")
    def test_integer_limit_applies_to_selected_and_skipped_values(self):
        saved = sys.get_int_max_str_digits()
        cap = sys.int_info.str_digits_check_threshold
        try:
            sys.set_int_max_str_digits(cap)
            for sign in ("", "-"):
                good = sign + "8" * cap
                bad = good + "9"
                self.assertEqual(bloodjson.extract('{"n":' + good + '}', ["n"]), int(good))
                for data in ['{"n":' + bad + ',"ok":2}', '{"ok":1,"n":[' + bad + ']}',
                             '{"n":' + bad + ',"n":0,"ok":1}']:
                    for path in [("ok",), ("n",), ("missing",)]:
                        with self.assertRaisesRegex(ValueError, "limit"):
                            bloodjson.extract(data, path)
            sys.set_int_max_str_digits(0)
            self.assertEqual(bloodjson.extract("[" + bad + ",0]", [0]), int(bad))
            self.assertEqual(bloodjson.extract("[" + bad + ",0]", [1]), 0)
        finally:
            sys.set_int_max_str_digits(saved)

    def test_depth_and_flat_array_navigation(self):
        raw = "[" * 1024 + "5" + "]" * 1024
        self.assertEqual(bloodjson.extract(raw, [0] * 1024), 5)
        self.assertEqual(bloodjson.extract(raw, [0] * 1023), [5])
        with self.assertRaisesRegex(bloodjson.JSONDecodeError, "nesting"):
            bloodjson.extract('[1,' + raw + ']', (0,))
        values = [None, True, False, {}, [], "a", "\n", "é", 14, -0.0] * 200
        raw = json.dumps(values)
        for offset in range(1, 11):
            self.assert_exact(bloodjson.extract(raw, (len(values) - offset,)), values[-offset])

    def test_references_outside_the_selection(self):
        # The first copy of each template is outside the selected list.
        # The outer template also references an earlier inner template.
        inner = '{"s":"' + 'x' * 80 + '","children":[{},[],{"a":[]}]' + '}'
        outer = '{"inner":' + inner + ',"last":["\\u0061",1],"id":0,"id":2}'
        doc = ('{"old":[{"first":' + inner + '}],"old":null,"more":[' + outer +
               '],"want":[' + ','.join([outer] * 24) + ']}')
        expected = json.loads(doc)
        for data in (doc, doc.encode()):
            got = bloodjson.extract(data, ("want",))
            self.assert_exact(got, expected["want"])
            self.assert_exact(bloodjson.extract(data, ("want", 21)), expected["want"][21])
            self.assertEqual(bloodjson.extract(data, ("want", 21, "inner", "s")), "x" * 80)
            for i, row in enumerate(got):
                self.assertEqual(row["inner"]["children"], [{}, [], {"a": []}])
                row["inner"]["children"][2]["a"].append(i)
            self.assert_exact(bloodjson.extract(data, ("want",)), expected["want"])

    def test_varying_shapes_and_paths(self):
        rng = random.Random(14573)
        for _ in range(80):
            rows = []
            for i in range(rng.randint(2, 15)):
                order = ["", str(i), "ordinary", "x\ny", "é", "💡", "q\""]
                rng.shuffle(order)
                rows.append({k: [i, rng.uniform(-1e9, 1e9), k, {"flag": i % 2 == 1}]
                             for k in order[:rng.randint(1, len(order))]})
            raw = json.dumps(rows, ensure_ascii=rng.choice([True, False])).encode()
            for i, row in enumerate(rows):
                key = rng.choice(list(row))
                path = (i, key, rng.randrange(4))
                self.assert_exact(bloodjson.extract(raw, path), lookup(rows, path))

    def test_private_path_encoding_is_bounds_checked(self):
        for malformed in (b"x", b"\0" * 8, struct.pack("<BQ", 3, 1),
                          struct.pack("<BQ", 0, 2**64 - 1), struct.pack("<BQ", 0, 3) + b"x"):
            with self.assertRaises(LookupError):
                bloodjson._native._extract(b'{"x": 1}', malformed)
        with self.assertRaises(TypeError):
            bloodjson._native._extract(b"null", bytearray())
