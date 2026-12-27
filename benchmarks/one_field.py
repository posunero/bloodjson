"""Compare parsing a UTF-8 document and returning just one scalar field."""
import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import random
import sys

import simdjson

from bench import measure
from parsers import parsers, parser_version

PATHS = {
    "canada": ["features", 0, "geometry", "coordinates", 0, 0, 0],
    "citm_catalog": ["performances", 0, "eventId"],
    "twitter": ["statuses", 0, "id"],
}


def lookup(decode, path):
    def read(data):
        value = decode(data)
        for key in path:
            value = value[key]
        return value
    return read


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=Path("build/fixtures"))
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--repeat", type=int, default=15)
    cli.add_argument("--ms", type=float, default=35)
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.repeat < 1 or args.ms <= 0:
        cli.error("--repeat and --ms must be positive")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    rng = random.Random(8259)
    loaders = parsers(["bloodjson", "json", "orjson", "rapidjson", "simdjson"])
    parser = simdjson.Parser()
    environment = dict(python=sys.version, cpu=args.cpu, repeat=args.repeat,
                       target_ms=args.ms, implementation=parser.implementation,
                       versions={k: parser_version(k) for k in loaders})
    # Only this scenario permits lazy proxy objects. Every path returns
    # the same Python scalar and discards the document before the next call.
    loaders["simdjson-lazy"] = parser.parse
    rows = []
    print("Median milliseconds per parse and field lookup")
    print(f"{'document':14}" + "".join(f"{m:>15}" for m in loaders))
    for name, path in PATHS.items():
        raw = (args.data / (name + ".json")).read_bytes()
        query = {k: lookup(load, path) for k, load in loaders.items()}
        gc.collect()
        times = measure(query, raw, args.repeat, args.ms / 1000, rng, reference=query["json"])
        if not all(t["exact"] for t in times.values()):
            raise ValueError(f"inconsistent field values in {name}")
        rows.append(dict(workload=name, input="bytes", path=path, bytes=len(raw),
                         sha256=hashlib.sha256(raw).hexdigest(), times=times))
        print(f"{name:14}" + "".join(f"{t['median_ns']/1e6:15.3f}" for t in times.values()),
              flush=True)
    if args.output:
        args.output.write_text(json.dumps(dict(environment=environment, results=rows),
                                          indent=2) + "\n")


if __name__ == "__main__":
    main()
