"""Summarize raw timings by comparing the per-case medians to bloodjson."""
import argparse
import json
from pathlib import Path
from statistics import geometric_mean, median


def summarize(rows):
    """A ratio above one favors bloodjson. Each input receives equal weight."""
    names = list(rows[0]["times"])
    for row in rows:
        if row["times"].keys() != rows[0]["times"].keys():
            raise ValueError("decoder set changed across results")
        for name, timing in row["times"].items():
            if not timing["exact"]:
                raise ValueError(f"{name} disagreed on {row['workload']}")
            if median(timing["samples_ns"]) != timing["median_ns"]:
                raise ValueError(f"inconsistent median for {name} on {row['workload']}")
    for name in names:
        if name == "bloodjson":
            continue
        ratios = [r["times"][name]["median_ns"] / r["times"]["bloodjson"]["median_ns"]
                  for r in rows]
        wins = sum(r > 1 for r in ratios)
        close = sum(1 / 1.05 <= r <= 1.05 for r in ratios)
        yield name, geometric_mean(ratios), median(ratios), wins, close


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path, help="JSON output from bench.py or one_field.py")
    cli.add_argument("--cases", nargs="+", help="choose specific workload names")
    args = cli.parse_args()
    rows = json.loads(args.report.read_text())["results"]
    if args.cases:
        rows = [r for r in rows if r["workload"] in args.cases]
    if not rows:
        cli.error("no matching results")
    groups = list(dict.fromkeys(row["input"] for row in rows))
    if len(groups) > 1:
        groups.append("combined")
    print("Ratio = other time / bloodjson time. Wins count lower bloodjson medians.")
    print("Close counts pairs where the slower time was at most 5% higher.")
    for group in groups:
        batch = [r for r in rows if group == "combined" or r["input"] == group]
        print(f"\n{group}, {len(batch)} cases")
        print(f"{'decoder':20} {'geo. mean':>10} {'median':>9} {'wins':>7} {'close':>7}")
        for name, mean, mid, wins, close in summarize(batch):
            print(f"{name:20} {mean:9.3f}x {mid:8.3f}x {wins:7} {close:7}")


if __name__ == "__main__":
    main()
