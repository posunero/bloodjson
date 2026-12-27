"""Consecutive objects can share names, never mutable Python values."""
import gc
import json
import sys
import unittest
import weakref

import bloodjson


def exact(obj):
    if isinstance(obj, dict):
        return type(obj), [(exact(k), exact(v)) for k, v in obj.items()]
    if isinstance(obj, list):
        return type(obj), list(map(exact, obj))
    return type(obj), obj.hex() if isinstance(obj, float) else obj


class RowTests(unittest.TestCase):
    def check(self, raw):
        expected = exact(json.loads(raw))
        for data in (raw, raw.encode()):
            self.assertEqual(exact(bloodjson.loads(data)), expected)

    def test_key_lengths_and_changes(self):
        for n in (*range(18), 31, 32, 63, 64, 65, 129):
            key = "a" * n
            init = [{key: i, "end": 1} for i in range(3)]
            for j in range(n + 1):
                other = key[:j] + "b" + key[j + 1:]
                rows = init + [{other: 3, "end": 1}, {key: 4, "": True}]
                self.check(json.dumps(rows, separators=(",", ":")))

    def test_column_counts_and_changes(self):
        for n in (1, 2, 5, 6, 10, 11, 21, 22, 42, 43, 63, 64, 65, 129):
            keys = [f"same{j:03d}tail" for j in range(n)]
            rows = [dict.fromkeys(keys, i) for i in range(6)]
            for j in range(n):
                changed = rows[4].copy()
                del changed[keys[j]]
                changed[keys[j] + "?"] = {"a": ["b"]}
                self.check(json.dumps(rows[:4] + [changed, rows[5]]))
            self.check(json.dumps(rows, indent=3))
            self.check(json.dumps(rows, separators=(",\r\n\t", "\t : \n")))

    def test_variants_and_rollback(self):
        vals = ['true', '0', 'false', 'null', '0.0', '-0.0', '7e999', '-1e-999',
                str(2**511), r'"\ud83c\udf4e"', r'"\udc01"', r'"\t\u0000"',
                '"香港"', '["ok",{"x":false}]', '{}', '[]', '{"a":{"b":[[]]}}']
        rows = [r'{"x":"\n","id":%d,"v":%s,"end":1}' % (i, v) for i, v in enumerate(vals)]
        for j in range(2, len(rows)):
            changed = rows[j].replace('"end"', r'"\u0065nd"')
            self.check("[" + ",".join(rows[:j] + [changed] + rows[j + 1:]) + "]")
        names = [json.dumps("名" + str(i), ensure_ascii=i % 7 == 6) for i in range(len(rows))]
        self.check("{" + ",".join(k + ":" + v for k, v in zip(names, rows)) + "}")

    def test_repeated_columns_and_type_changes(self):
        # The first rows agree in all columns except the running index.
        # Exercise both ends of the column mask and the width limit.
        changes = [0.0, -0.0, 0, False, 1, 1.0, True, None, 2**100, -2**63,
                   "aa🌼bb", "aa🌸bb", "aa\nbb", {"z": []}, [], 0.0]
        for n in (1, 4, 63, 64, 65):
            keys = [f"f{j}" for j in range(n)]
            rows = []
            for i, value in enumerate([0.0] * 10 + changes * 2):
                row = dict.fromkeys(keys, "still the same")
                row[keys[0]] = 123456789 + i // 9
                row[keys[-1]] = value
                row[keys[n // 2]] = i
                rows.append(row)
            raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":"))
            self.check(raw)
            if n > 1:
                got = bloodjson.loads(raw)
                got[23][keys[-1]]["z"].append(None)
                self.assertEqual(got[39][keys[-1]], {"z": []})
                for i in range(len(rows)):
                    self.assertEqual(exact(bloodjson.extract(raw, (i,))), exact(rows[i]))

    def test_stable_columns_across_nested_rows_and_new_layouts(self):
        rows = []
        for i in range(45):
            v = "A🌻B" if i < 16 else "A🌕B"
            if i in (12, 13, 18):
                v = [{"n": i}]
            rows.append({"label": v, "id": i, "temp": -0.0 if i < 21 else 0.0})
        other = [{"id": i, "label": -20000, "temp": None} for i in range(22)]
        for indent in (None, 2):
            raw = json.dumps([rows, other, rows], ensure_ascii=False, indent=indent)
            self.check(raw)
            out = bloodjson.loads(raw)
            out[0][12]["label"][0]["n"] = 88
            self.assertEqual(out[0][13]["label"], [{"n": 13}])
            self.assertEqual(out[2][12]["label"], [{"n": 12}])

    def test_duplicate_keys_and_lookup(self):
        for last in ('"k"', r'"\u006b"'):
            rows = ['{"k":0,"":true,%s:[%d],"z":%d}' % (last, i, i) for i in range(15)]
            raw = '{"a":0,"a":[' + ",".join(rows) + ']}'
            self.check(raw)
            for i in range(len(rows)):
                self.assertEqual(bloodjson.extract(raw, ("a", i, "k", 0)), i)
                self.assertEqual(list(bloodjson.extract(raw, ("a", i))), ["k", "", "z"])

    def test_invalid_row_after_match(self):
        prefix = b'[{"ab":1,"data":[]},{"ab":2,"data":[]},{"ab":3,"data":[]},'
        row = br'{"ab":4,"data":[{"v":"\u1234"}]}'
        for i in range(len(row)):
            for bad in (row[:i], row[:i] + b"\0" + row[i + 1:], row[:i] + b"\xff" + row[i + 1:]):
                raw = prefix + bad + b"]"
                error = UnicodeDecodeError if b"\xff" in bad else bloodjson.JSONDecodeError
                with self.assertRaises(error) as err:
                    bloodjson.loads(raw)
                with self.assertRaises(error) as got:
                    bloodjson.extract(raw, (0, "ab"))
                self.assertEqual(err.exception.args, got.exception.args)
        for value in ('[0,]', '[,1]', '{"x":false,}', '{"x" :}', '[{"a": 2]]',
                      '01', '-.1', '1e-', 'NaN', 'falsee', r'"\u0X00"', '"a\nb"'):
            with self.assertRaises(bloodjson.JSONDecodeError):
                bloodjson.loads(prefix + b'{"ab":4,"data":' + value.encode() + b'}]')

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"), "interpreter lacks digit limit")
    def test_skipped_and_overwritten_integers(self):
        saved = sys.get_int_max_str_digits()
        self.addCleanup(sys.set_int_max_str_digits, saved)
        limit = sys.int_info.str_digits_check_threshold
        sys.set_int_max_str_digits(limit)
        for spec in ('{"i":%d,"v":%s}', '{"i":%d,"v":[%s]}', '{"i":%d,"v":%s,"v":1}'):
            rows = [spec % (i, "20000") for i in range(12)]
            rows[9] = spec % (9, "-" + "1" * (limit + 1))
            raw = "[" + ",".join(rows) + "]"
            for path in ((), (0,), (9,), (9, "v"), (12,)):
                with self.assertRaisesRegex(ValueError, "limit"):
                    bloodjson.extract(raw, path)

    def test_mutation_and_gc(self):
        class Marker:
            pass

        for child in (None, [], {"z": []}):
            raw = json.dumps([{"id": i, "child": child} for i in range(100)]).encode()
            buf = bytearray(raw)
            rows = bloodjson.loads(buf)
            row = rows[40]
            copy = bloodjson.extract(memoryview(buf), (40,))
            buf[:] = b"x"
            bloodjson.clear_key_cache()
            self.assertEqual(row, copy)
            self.assertEqual(row.copy(), copy)
            self.assertEqual(row | {"id": -1}, {"id": -1, "child": child})
            if child is not None:
                a = row["child"] if isinstance(child, list) else row["child"]["z"]
                a.append(999)
                self.assertEqual(copy["child"], child)
                self.assertEqual(rows[41]["child"], child)
                del a
            else:
                row["child"] = []
            self.assertEqual(row.pop("id"), 40)
            row.update({i: i for i in range(256)})
            self.assertEqual(row.popitem(), (255, 255))
            row.clear()
            self.assertEqual(bloodjson.loads(raw)[40], copy)
            # Make a cycle using the original child, before any mutating
            # operation on the dictionary could correct its GC tracking.
            if isinstance(child, list):
                marker = Marker()
                ref = weakref.ref(marker)
                rows[70]["child"].extend((rows[70], marker))
                del marker, rows
                gc.collect()
                self.assertIsNone(ref())

    def test_reentrant_collection(self):
        doc = json.dumps([{"id": i, "child": {"xs": [i]}} for i in range(500)])
        expected = json.loads(doc)
        results = []

        def callback(phase, info):
            if phase == "start" and not results:
                bloodjson.clear_key_cache()
                results.append(bloodjson.loads('[{"id":1},{"id":2},{"id":3}]'))

        thresholds = gc.get_threshold()
        try:
            gc.callbacks.append(callback)
            gc.set_threshold(50)
            rows = bloodjson.loads(doc)
        finally:
            gc.callbacks.remove(callback)
            gc.set_threshold(*thresholds)
        self.assertEqual(rows, expected)
        if results:
            self.assertEqual(results[0], [{"id": 1}, {"id": 2}, {"id": 3}])
