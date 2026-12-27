"""Read recorded raw samples or a directory of quick.py output."""
import json
import statistics
import sys
import zipfile
from pathlib import Path


def read(folder):
    if folder.is_dir():
        return [json.loads(f.read_bytes()) for f in sorted(folder.glob("*-*.json"))]
    with zipfile.ZipFile(folder) as z:
        return [json.loads(z.read(f)) for f in sorted(z.namelist())]


def compare(runs, name, key):
    times = [r["results"][name] for r in runs]
    if any(key not in t or not t[key]["exact"] for t in times):
        return None
    assert all(t["bloodjson"]["exact"] for t in times)
    return statistics.median(t[key]["median_ns"] / t["bloodjson"]["median_ns"] for t in times)


def summary(runs):
    names = list(runs[0]["results"])
    assert all(list(r["results"]) == names and r["skipped"] == runs[0]["skipped"] for r in runs)
    print("Input", runs[0]["input"], "trials", len(runs), "files", len(names))
    print("Reference exclusions", runs[0]["skipped"])
    for key in ("previous", "orjson", "simdjson", "rapidjson", "json", "twin"):
        results = {n: compare(runs, n, key) for n in names}
        for n, v in results.items():
            if v is None:
                print("Rejected or disagreed", key, n)
        for group in ("", "vega", "schemas") if key in ("previous", "orjson") else ("",):
            scores = [v for n, v in results.items() if n.startswith(group) and v is not None]
            if scores:
                print(key, group or "all", len(scores),
                      f"{statistics.geometric_mean(scores):.4f}x",
                      "wins", sum(s > 1 for s in scores),
                      "at least 1.5x", sum(s >= 1.5 for s in scores))


if __name__ == "__main__":
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("samples.zip")
    data = read(source)
    for kind in ("bytes", "str"):
        subset = [r for r in data if r["input"] == kind]
        if subset:
            summary(subset)
