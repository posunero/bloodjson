"""Time full decodes of changing documents, including Python result destruction."""
import argparse
import gc
import hashlib
import json
import os
import platform
import random
import statistics
import sys
import timeit
from pathlib import Path

from bench import same
from parsers import parser_version, parsers


def make_batch(name, seed, count):
    """Each workload gets its own reproducible stream, independent of timing order."""
    rng = random.Random(f"{seed}/{name}")
    docs = []
    for i in range(count):
        if name == "events":
            obj = {"seq": i, "id": rng.getrandbits(52), "kind": rng.choice(["in", "out"]),
                   "ok": rng.choice([True, False, None]), "ms": rng.randint(1, 99999) / 10}
        elif name == "inventory":
            rows = []
            for j in range(rng.randint(5, 22)):
                items = [("sku", f"{i}-{j}-{rng.getrandbits(24):06x}"),
                         ("in_stock", rng.choice([True, False])),
                         ("price", rng.randint(1, 500000) / 100),
                         ("size", [rng.randrange(100) for _ in range(3)]),
                         ("labels", {"name": f"item-{j}", "location": rng.randrange(200)})]
                if rng.random() < 0.4:
                    items.append(("sold", rng.randrange(1, 10000)))
                rng.shuffle(items)
                rows.append(dict(items))
            obj = {"page": i, "rows": rows}
        elif name == "messages":
            fragments = ["a short note", "déjà vu", "東京", "اَلْعَرَبِيَّةُ", "🐳",
                         'user says "yes"', "line one\nline two", "a\tb", "a\\b", "Δ"]
            obj = [{"id": i * 100 + j, "msg": " ".join(rng.choices(fragments, k=rng.randint(1, 9)))}
                   for j in range(rng.randint(8, 48))]
        elif name == "readings":
            obj = [[rng.choice([rng.uniform(-700, 700), rng.randint(-2**47, 2**47), None])
                    for _ in range(rng.randint(2, 11))] for _ in range(rng.randint(16, 72))]
        elif name == "maps":
            obj = {f"node-{i}-{j}-{rng.getrandbits(32):08x}": rng.randint(-10000, 10000)
                   for j in range(rng.randint(15, 100))}
        else:
            raise ValueError(name)
        options = rng.choice([{"separators": (",", ":")}, {}, {"indent": 2}])
        docs.append(json.dumps(obj, ensure_ascii=rng.choice([True, False]), **options).encode())
    return docs


WORKLOADS = ("events", "inventory", "messages", "readings", "maps")


def measure_batch(loaders, docs, repeat, seconds, order, gc_enabled):
    expected = [json.loads(doc) for doc in docs]
    tests, times = {}, {}
    for name, load in loaders.items():
        recursive = name == "simdjson-reuse"
        mismatches = sum(not same(load(doc, True) if recursive else load(doc), value)
                         for doc, value in zip(docs, expected))
        if mismatches and name in ("bloodjson", "previous"):
            raise ValueError(f"{name} disagrees with json.loads on rotating data")
        # Every timed loop traverses all documents. No input construction,
        # concatenation, disk reads, or output equality checks in the timer.
        expr = "load(doc, True)" if recursive else "load(doc)"
        timer = timeit.Timer(f"for doc in docs: {expr}",
                             setup="gc.enable()" if gc_enabled else "pass",
                             globals={"gc": gc, "docs": docs, "load": load})
        n = 1
        while (elapsed := timer.timeit(n)) < seconds / 8:
            n *= 5
        tests[name] = timer
        times[name] = dict(loops=max(1, round(n * seconds / elapsed)),
                           exact=not mismatches, mismatches=mismatches, samples_ns=[])
    del expected
    names = list(loaders)
    for _ in range(repeat):
        order.shuffle(names)
        for name in names:
            if gc_enabled:
                gc.collect()
            result = times[name]
            n = result["loops"]
            elapsed = tests[name].timeit(n)
            result["samples_ns"].append(elapsed * 1e9 / (n * len(docs)))
    for result in times.values():
        result["median_ns"] = statistics.median(result["samples_ns"])
    return times


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--count", type=int, default=64)
    cli.add_argument("--seed", type=int, default=69181, help="document seed")
    cli.add_argument("--order-seed", type=int, default=8259)
    cli.add_argument("--repeat", type=int, default=15)
    cli.add_argument("--ms", type=float, default=35)
    cli.add_argument("--cpu", type=int)
    cli.add_argument("--gc", choices=("on", "off"), default="off")
    cli.add_argument("--parsers", nargs="+", default=["bloodjson", "orjson", "simdjson",
                                                      "rapidjson", "json"])
    cli.add_argument("--reuse", action="store_true")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if min(args.repeat, args.ms, args.count) <= 0:
        cli.error("count, ms and repeat must be positive")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    loaders = parsers(args.parsers)
    if not {"bloodjson", "json"} <= loaders.keys():
        cli.error("please include bloodjson and json")
    if args.reuse and "simdjson" in loaders:
        loaders["simdjson-reuse"] = sys.modules["simdjson"].Parser().parse
    if args.reuse and "rapidjson" in loaders:
        loaders["rapidjson-reuse"] = sys.modules["rapidjson"].Decoder()
    env = dict(python=sys.version, platform=platform.platform(), cpu=args.cpu, gc=args.gc,
               hash_seed=os.environ.get("PYTHONHASHSEED", "random"), order_seed=args.order_seed,
               repeat=args.repeat, target_ms=args.ms, count=args.count, data_seed=args.seed,
               versions={k: parser_version(k) for k in loaders})
    order = random.Random(args.order_seed)
    rows = []
    print("Median microseconds per document (* output differs from json)")
    print("workload".ljust(14), *(k.rjust(15) for k in loaders))
    for name in WORKLOADS:
        docs = make_batch(name, args.seed, args.count)
        digest = hashlib.sha256()
        for raw in docs:
            digest.update(len(raw).to_bytes(8, "little"))
            digest.update(raw)
        gc.collect()
        times = measure_batch(loaders, docs, args.repeat, args.ms / 1000, order, args.gc == "on")
        rows.append(dict(workload=name, input="bytes", bytes=sum(map(len, docs)), count=len(docs),
                         sha256=digest.hexdigest(), times=times))
        print(name.ljust(14), *(f"{x['median_ns'] / 1000:14.3f}" + (" " if x["exact"] else "*")
                               for x in times.values()), flush=True)
    if args.output:
        args.output.write_text(json.dumps(dict(environment=env, results=rows), indent=2) + "\n")


if __name__ == "__main__":
    main()
