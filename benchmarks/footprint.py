"""Measure Linux process memory around one full decode, separate from timing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
from statistics import median
import subprocess
import sys
import tempfile


# Keep the parent benchmark's imports, large inputs, validation objects and
# allocations out of the child. Linux VmHWM is a process high-water mark.
WORKER = """
import gc, sys
load = __import__(sys.argv[1]).loads
with open(sys.argv[2], 'rb') as f:
    data = f.read()

def status():
    with open('/proc/self/status') as f:
        values = {k: int(v.split()[0]) for k, v in (s.split(':', 1) for s in f)
                  if k in ('VmRSS', 'VmHWM')}
    return values['VmRSS'], values['VmHWM']

gc.collect()
gc.disable()
before = status()
result = load(data)
after = status()
print(*before, *after)
"""


def run(args, folder):
    from bench import same
    from parsers import parser_version, parsers
    from run_round3 import PUBLIC, comparison_packages

    hashes = comparison_packages(folder, args.previous)
    sys.path.insert(0, str(folder))
    loaders = parsers(["bloodjson", "previous", "orjson", "simdjson", "rapidjson", "json"])
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    rng = random.Random(args.seed)
    seeds = [rng.randrange(1, 2**32) for _ in range(args.repeat)]
    meta = dict(python=sys.version, platform=platform.platform(), cpu=args.cpu,
                versions={k: parser_version(k) for k in loaders}, extensions=hashes,
                seed=args.seed, hash_seeds=seeds, unit="KiB", gc=False)
    rows = []
    for name in PUBLIC:
        path = args.data / (name + ".json")
        data = path.read_bytes()
        expected = json.loads(data)
        for key, load in loaders.items():
            if not same(load(data), expected):
                raise ValueError(f"{key} disagrees with json on {name}")
        samples = {key: [] for key in loaders}
        order = list(loaders)
        for seed in seeds:
            rng.shuffle(order)
            env = dict(os.environ, PYTHONPATH=str(folder), PYTHONHASHSEED=str(seed))
            for key in order:
                output = subprocess.check_output([sys.executable, "-c", WORKER, key, str(path)],
                                                 env=env, timeout=60)
                start, high, live, peak = map(int, output.split())
                if min(start, live) <= 0 or high < start or peak < max(high, live):
                    raise ValueError("inconsistent resident set measurements")
                samples[key].append(dict(before=start, peak_before=high, after=live, peak=peak))
        rows.append(dict(workload=name, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                         samples=samples))
    return dict(environment=meta, results=rows)


def display(report):
    print("Median peak process RSS (MiB) and increase in peak after loads (MiB).")
    names = list(report["environment"]["versions"])
    print("file".ljust(14), *(k.rjust(20) for k in names))
    for row in report["results"]:
        cells = []
        for name in names:
            samples = row["samples"][name]
            peak = median(s["peak"] for s in samples) / 1024
            change = median(s["peak"] - s["peak_before"] for s in samples) / 1024
            cells.append(f"{peak:.1f} (+{change:.1f})".rjust(20))
        print(row["workload"].ljust(14), *cells)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--previous", type=Path, help="trusted 0.2.0 wheel for this interpreter")
    source.add_argument("--read", type=Path, help="summarize an existing JSON report")
    cli.add_argument("--data", type=Path, default=Path("build/fixtures"))
    cli.add_argument("--repeat", type=int, default=5)
    cli.add_argument("--seed", type=int, default=8259)
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.read:
        display(json.loads(args.read.read_text()))
    else:
        if not Path("/proc/self/status").exists() or args.repeat < 1:
            cli.error("need Linux /proc and a positive repeat count")
        with tempfile.TemporaryDirectory() as tmp:
            report = run(args, Path(tmp))
        display(report)
        if args.output:
            with args.output.open("x") as f:
                json.dump(report, f, indent=2)
                f.write("\n")
