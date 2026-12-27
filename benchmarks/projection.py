"""Validate and return a field. These are separate from full loads timings."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import random
import sys

import bloodjson
import simdjson

from bench import measure
from one_field import PATHS, lookup
from parsers import parser_version, parsers


def paths(doc, first):
    # Keep the existing first field, navigate to the corresponding last
    # element at each array step, then request the entire first parent.
    yield "first", first
    last = []
    value = doc
    for step in first:
        if isinstance(step, int):
            step = len(value) - 1
        last.append(step)
        value = value[step]
    yield "last", last
    yield "container", first[:-1]


def select(path):
    # Include public path conversion on every call.
    return lambda raw: bloodjson.extract(raw, path)


def materialize(parse, path, expected):
    read = lookup(parse, path)
    if isinstance(expected, list):
        return lambda raw: read(raw).as_list()
    if isinstance(expected, dict):
        return lambda raw: read(raw).as_dict()
    return read


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=Path("build/fixtures"))
    cli.add_argument("--github", type=Path, default=Path("build/orjson/github.json"))
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--repeat", type=int, default=15)
    cli.add_argument("--ms", type=float, default=35)
    cli.add_argument("--order-seed", type=int, default=8259)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.repeat < 1 or args.ms <= 0:
        cli.error("repeat and ms must be positive")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    rng = random.Random(args.order_seed)
    full = parsers(["bloodjson", "orjson", "rapidjson", "simdjson", "json"])
    parser = simdjson.Parser()
    versions = {name: parser_version(name) for name in full}
    versions["bloodjson-extract"] = versions["bloodjson"]
    versions["simdjson-lazy"] = versions["simdjson"]
    env = dict(python=sys.version, cpu=args.cpu, repeat=args.repeat, target_ms=args.ms,
               order_seed=args.order_seed, hash_seed=os.environ.get("PYTHONHASHSEED", "random"),
               implementation=parser.implementation, versions=versions, task="projection")
    rows = []
    print("Median milliseconds per query, including conversion of the selected value")
    print("query".ljust(25), *(k.rjust(17) for k in versions))
    for name, first in {**PATHS, "github": [0, "actor", "id"]}.items():
        filename = args.github if name == "github" else args.data / (name + ".json")
        raw = filename.read_bytes()
        reference = json.loads(raw)
        for kind, path in paths(reference, first):
            queries = {k: lookup(load, path) for k, load in full.items()}
            queries["bloodjson-extract"] = select(path)
            queries["simdjson-lazy"] = materialize(parser.parse, path, queries["json"](raw))
            gc.collect()
            times = measure(queries, raw, args.repeat, args.ms / 1000, rng, reference=queries["json"])
            if not all(t["exact"] for t in times.values()):
                raise ValueError(f"inconsistent results on {name} {path}")
            workload = f"{name}-{kind}"
            rows.append(dict(workload=workload, input="bytes", path=path, bytes=len(raw),
                             sha256=hashlib.sha256(raw).hexdigest(), times=times))
            print(workload.ljust(25), *(f"{x['median_ns'] / 1e6:17.3f}" for x in times.values()),
                  flush=True)
    if args.output:
        args.output.write_text(json.dumps(dict(environment=env, results=rows), indent=2) + "\n")


if __name__ == "__main__":
    main()
