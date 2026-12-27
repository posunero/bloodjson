"""Time the first full decode in a fresh interpreter, with no prior loads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys

from bench import same
from parsers import parser_version, parsers


# Avoid warming either decoder in the timed process. Keep startup, imports,
# disk access and GC outside the timer. Discard the result before timing ends.
WORKER = """
import gc, importlib, sys, time
from pathlib import Path
load = importlib.import_module(sys.argv[1]).loads
data = Path(sys.argv[2]).read_bytes()
gc.collect()
gc.disable()
start = time.perf_counter_ns()
load(data)
print(time.perf_counter_ns() - start)
"""


def measure(path, loaders, seeds, rng):
    data = path.read_bytes()
    expected = json.loads(data)
    for name, load in loaders.items():
        if not same(load(data), expected):
            raise ValueError(f"{name} disagreed with json on {path}")
    samples = {name: [] for name in loaders}
    order = list(samples)
    for seed in seeds:
        rng.shuffle(order)
        env = dict(os.environ, PYTHONHASHSEED=str(seed))
        for name in order:
            ns = subprocess.check_output(
                [sys.executable, "-c", WORKER, name, str(path)], env=env, timeout=60
            )
            samples[name].append(int(ns))
    times = {name: dict(median_ns=statistics.median(v), samples_ns=v, loops=1, exact=True)
             for name, v in samples.items()}
    print(path.name, " ".join(f"{k} {v['median_ns'] / 1e6:.3f} ms" for k, v in times.items()),
          flush=True)
    return dict(workload=path.stem, input="bytes", bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(), times=times)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=Path("build/orjson"))
    cli.add_argument("--cpu", type=int, help="pin the driver and its children to one CPU (Linux)")
    cli.add_argument("--repeat", type=int, default=31)
    cli.add_argument("--seed", type=int, default=8259)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    files = sorted(args.data.glob("*.json"))
    if not files or args.repeat < 1:
        cli.error("need JSON files in --data and a positive --repeat")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    rng = random.Random(args.seed)
    seeds = [rng.randrange(1, 2**32) for _ in range(args.repeat)]
    loaders = parsers(["bloodjson", "orjson", "json"])
    meta = dict(python=sys.version, platform=platform.platform(), cpu=args.cpu,
                versions={k: parser_version(k) for k in loaders}, repeat=args.repeat,
                seed=args.seed, hash_seeds=seeds, fresh_process_per_sample=True)
    rows = [measure(path, loaders, seeds, rng) for path in files]
    if args.output:
        args.output.write_text(json.dumps(dict(environment=meta, results=rows), indent=2) + "\n")


if __name__ == "__main__":
    main()
