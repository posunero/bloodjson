"""Score JSONTestSuite using parser defaults on the original bytes."""
import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from parsers import parsers

SUITE = Path(__file__).resolve().parents[1] / "tests" / "data" / "JSONTestSuite.zip"


def accepted(load, data):
    try:
        load(data)
    except (ValueError, RecursionError, OverflowError):
        return False
    return True


def run_native(binary, data):
    result = subprocess.run([binary], input=data, capture_output=True, timeout=10)
    if result.returncode == 0:
        return True
    if result.returncode == 1 and result.stderr.startswith(b"byte "):
        return False
    raise RuntimeError(f"native exit {result.returncode}: {result.stderr!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parsers", nargs="+")
    parser.add_argument("--variants", action="store_true",
                        help="also test reused decoders and RapidJSON with allow_nan=False")
    parser.add_argument("--native", type=Path, help="optional Blood example executable")
    parser.add_argument("--output", type=Path, help="record every file's disposition as JSON")
    opts = parser.parse_args()
    decoders = parsers(opts.parsers)
    if opts.variants:
        if "rapidjson" in decoders:
            decoders["rapidjson-strict"] = partial(decoders["rapidjson"], allow_nan=False)
            decoders["rapidjson-reuse"] = sys.modules["rapidjson"].Decoder()
        if "simdjson" in decoders:
            decoders["simdjson-reuse"] = partial(sys.modules["simdjson"].Parser().parse,
                                                  recursive=True)
    checks = {name: (lambda data, f=load: accepted(f, data)) for name, load in decoders.items()}
    if opts.native:
        checks["blood-native"] = lambda data: run_native(opts.native.resolve(), data)
    results = {}
    failed = False
    with zipfile.ZipFile(SUITE) as corpus:
        cases = {f: corpus.read(f) for f in corpus.namelist()}
    if Counter(n[0] for n in cases) != {"y": 95, "n": 188, "i": 35}:
        raise ValueError("unexpected test corpus")
    print("parser          accepted y    rejected n   mandatory    accepted i (unscored)")
    for name, check in checks.items():
        result = {case: check(raw) for case, raw in cases.items()}
        results[name] = result
        passed = Counter(n[0] for n, ok in result.items() if ok != n.startswith("n_"))
        score = passed["y"] + passed["n"]
        print(f"{name:16} {passed['y']:5}/95      {passed['n']:5}/188     "
              f"{score:5}/283      {passed['i']:5}/35")
        if score != 283 and name in {"bloodjson", "blood-native"}:
            failed = True
            for n, ok in result.items():
                if n[0] in "yn" and ok == n.startswith("n_"):
                    print(f"  {n}")
    if opts.output:
        opts.output.write_text(json.dumps(results, indent=2) + "\n")
    if "blood-native" in results and "bloodjson" in results:
        if results["blood-native"] != results["bloodjson"]:
            raise SystemExit("Blood and Python bindings disagreed")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
