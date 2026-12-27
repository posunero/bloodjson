"""Exercise the entire Unicode scalar range through both input paths."""
import json
import unittest

import bloodjson


class UnicodeTests(unittest.TestCase):
    def test_spans_between_escapes_and_at_eof(self):
        for n in range(35):
            for code in (r"\n", r"\\", r'\"', r"\u0000", r"\udfff", r"\ud83d\udca1"):
                for suffix in ("", "é", "📂"):
                    fragment = "x" * n + suffix
                    literal = '"' + fragment + code + fragment + code + fragment + '"'
                    expected = json.loads(literal)
                    self.assertEqual(bloodjson.loads(literal.encode()), expected)
                    raw = "[" + ",".join([literal] * 6) + "]"
                    self.assertEqual(bloodjson.loads(raw), [expected] * 6)
                    with self.assertRaises(bloodjson.JSONDecodeError):
                        bloodjson.loads(literal[:-1].encode())

    def test_all_unicode_scalars(self):
        for lo, hi in ((0, 0xD800), (0xE000, 0x110000)):
            for first in range(lo, hi, 4096):
                text = "".join(map(chr, range(first, min(hi, first + 4096))))
                for ascii_only in (False, True):
                    raw = json.dumps(text, ensure_ascii=ascii_only)
                    self.assertEqual(bloodjson.loads(raw), text, hex(first))
                    self.assertEqual(bloodjson.loads(raw.encode()), text, hex(first))

    def test_every_utf16_unit_in_isolation(self):
        for first in range(0, 65536, 1024):
            points = range(first, first + 1024)
            raw = "[" + ",".join(f'"\\u{n:04X}"' for n in points) + "]"
            self.assertEqual(bloodjson.loads(raw), list(map(chr, points)))

    def test_multibyte_start_and_truncation(self):
        for edge in range(65):
            for unit in ("¢", "€", "ࠀ", "퟿", "𐀀", "\U0010ffff"):
                buf = unit.encode()
                prefix = b'"' + edge * b"x"
                suffix = b"x" * 160 + b'"'
                good = prefix + buf + suffix
                self.assertEqual(bloodjson.loads(good), json.loads(good))
                for end in range(1, len(buf)):
                    with self.assertRaises(UnicodeDecodeError):
                        bloodjson.loads(prefix + buf[:end] + suffix)


if __name__ == "__main__":
    unittest.main()
