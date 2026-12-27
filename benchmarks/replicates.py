"""Summarize paired decoder timings from independent bench.py processes."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import geometric_mean, median

from summarize import summarize


def collect(paths):
    groups = defaultdict(list)
    fixtures = None
    versions = None
    seen = set()
    for path in sorted(paths):
        if path.resolve() in seen:
            raise ValueError(f"{path} was supplied twice")
        seen.add(path.resolve())
        report = json.loads(path.read_text())
        env, rows = report["environment"], report["results"]
        if not rows:
            raise ValueError(f"{path} has no measurements")
        # Recalculate the reported medians and reject any divergent decoder.
        list(summarize(rows))
        if rows[0]["times"].keys() != env["versions"].keys():
            raise ValueError(f"{path} has missing decoder versions")
        for row in rows:
            for timing in row["times"].values():
                samples = timing["samples_ns"]
                if len(samples) != env["repeat"] or timing["loops"] < 1 or min(samples) <= 0:
                    raise ValueError(f"{path} has an invalid timing batch")
        current = {(r["workload"], r["input"]): (r["bytes"], r["sha256"]) for r in rows}
        if len(current) != len(rows) or (fixtures is not None and current != fixtures):
            raise ValueError(f"{path} has different inputs or duplicate results")
        fixtures = current
        decoders = {k: v for k, v in env["versions"].items() if k != "json"}
        if versions is not None and versions != decoders:
            raise ValueError(f"{path} has different decoder versions")
        versions = decoders
        groups[env["python"].split()[0]].append(rows)
    return groups


def compare(runs, rival):
    cases = defaultdict(list)
    for rows in runs:
        for row in rows:
            key = row["workload"], row["input"]
            cases[key].append({m: t["median_ns"] for m, t in row["times"].items()})
    for key, samples in cases.items():
        times = {name: median(s[name] for s in samples) / 1e6 for name in samples[0]}
        ratios = [s[rival] / s["bloodjson"] for s in samples]
        wins = sum(r > 1 for r in ratios)
        yield key, times, median(ratios), wins


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("reports", nargs="+", type=Path)
    cli.add_argument("--rival", default="orjson")
    args = cli.parse_args()
    print("Times in ms. Each column is the median of the per-process measurements.")
    print(f"Ratios pair {args.rival} / bloodjson within each process. Above 1 favors bloodjson.")
    for version, runs in sorted(collect(args.reports).items()):
        names = list(runs[0][0]["times"])
        if args.rival not in names:
            cli.error(f"{args.rival} missing from timing data")
        noun = "process" if len(runs) == 1 else "processes"
        print(f"\nCPython {version}, {len(runs)} {noun}")
        print(f"{'workload':14} {'input':10} " + " ".join(f"{m:>10}" for m in names) +
              "     ratio     wins")
        result = list(compare(runs, args.rival))
        for (workload, kind), times, ratio, wins in result:
            print(f"{workload:14} {kind:10} " + " ".join(f"{times[m]:10.3f}" for m in names) +
                  f"   {ratio:6.3f}x {wins:4}/{len(runs)}")
        geo = geometric_mean(row[2] for row in result)
        wins = sum(row[2] > 1 for row in result)
        print(f"Geometric mean {geo:.3f}x, {wins}/{len(result)} lower paired medians")


if __name__ == "__main__":
    main()
