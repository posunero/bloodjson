"""Run all of Nicolas Seriot's JSONTestSuite parsing cases offline."""
import json
from pathlib import Path
import unittest
import zipfile

import bloodjson

SUITE = Path(__file__).with_name("data") / "JSONTestSuite.zip"


class CorpusTests(unittest.TestCase):
    def test_json_test_suite(self):
        total = {"y": 0, "n": 0, "i": 0}
        with zipfile.ZipFile(SUITE) as corpus:
            for name in corpus.namelist():
                with self.subTest(file=name):
                    data = corpus.read(name)
                    total[name[0]] += 1
                    if name.startswith("y_"):
                        self.assertEqual(bloodjson.loads(data), json.loads(data))
                    elif name.startswith("n_"):
                        with self.assertRaises(ValueError):
                            bloodjson.loads(data)
                    else:
                        # Test our policy without scoring optional cases.
                        try:
                            expected = json.loads(data.decode("utf-8"))
                        except ValueError:
                            with self.assertRaises(ValueError):
                                bloodjson.loads(data)
                        else:
                            self.assertEqual(bloodjson.loads(data), expected)
        self.assertEqual(total, {"y": 95, "n": 188, "i": 35})

    def test_required_cases_with_padding(self):
        # Most corpus documents are smaller than one vector. Shift their
        # contents across all 32 lanes and supply enough trailing whitespace
        # to exercise the large-input code, even for one-character scalars.
        tail = b"\r\n" + b" " * 2048
        with zipfile.ZipFile(SUITE) as corpus:
            for name in corpus.namelist():
                if name.startswith("i_"):
                    continue
                data = corpus.read(name)
                valid = name.startswith("y_")
                expected = json.loads(data) if valid else None
                for offset in range(32):
                    raw = b" " * offset + data + tail
                    with self.subTest(file=name, offset=offset):
                        if valid:
                            self.assertEqual(bloodjson.loads(raw), expected)
                        else:
                            with self.assertRaises(ValueError):
                                bloodjson.loads(raw)

    def test_valid_cases_in_repeated_objects(self):
        with zipfile.ZipFile(SUITE) as corpus:
            for name in corpus.namelist():
                if not name.startswith("y_"):
                    continue
                with self.subTest(file=name):
                    item = b'{"padding":"' + b"x" * 64 + b'","value":' + corpus.read(name) + b'}'
                    raw = b"[" + b",".join([item] * 25) + b"]"
                    decoded = bloodjson.loads(raw)
                    self.assertEqual(decoded, json.loads(raw))
                    self.assertEqual(len({id(v) for v in decoded}), 25)


if __name__ == "__main__":
    unittest.main()
