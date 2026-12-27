"""Run all of Nicolas Seriot's JSONTestSuite parsing cases offline."""
import json
from pathlib import Path
import unittest
import zipfile

import bloodjson


class CorpusTests(unittest.TestCase):
    def test_json_test_suite(self):
        path = Path(__file__).with_name("data") / "JSONTestSuite.zip"
        total = {"y": 0, "n": 0, "i": 0}
        with zipfile.ZipFile(path) as corpus:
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


if __name__ == "__main__":
    unittest.main()
