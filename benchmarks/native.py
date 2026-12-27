"""Measure native Blood document creation separately from Python object conversion."""
import argparse
import hashlib
import json
import os
import statistics
import subprocess
from pathlib import Path

from cases import cases


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--binary", type=Path, default=Path("build/measure"))
    cli.add_argument("--cpu", type=int, help="pin the driver and child to one CPU (Linux)")
    cli.add_argument("--data", type=Path, help="include *.json in this directory")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    if args.data and not any(args.data.glob("*.json")):
        cli.error("no JSON files in --data")
    results = []
    print(f"{'workload':14} {'bytes':>9} {'µs/parse':>11} {'MB/s':>10}")
    for name, data in cases(args.data):
        raw = subprocess.check_output([args.binary.resolve()], input=data, timeout=90)
        samples, loops = [], []
        for line in raw.splitlines():
            n, ns = map(int, line.split())
            loops.append(n)
            samples.append(ns / n)
        if len(samples) != 13 or len(set(loops)) != 1:
            raise ValueError(f"unexpected timing output for {name}")
        median = statistics.median(samples)
        mb_s = 1e3 * len(data) / median
        results.append(dict(workload=name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                            samples_ns=samples, loops=loops[0], median_ns=median, mb_s=mb_s))
        print(f"{name:14} {len(data):9} {median / 1000:11.3f} {mb_s:10.2f}", flush=True)
    if args.output:
        args.output.write_text(json.dumps(dict(cpu=args.cpu, results=results), indent=2) + "\n")


if __name__ == "__main__":
    main()
