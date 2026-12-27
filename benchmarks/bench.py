"""Compare full loads calls, including object construction and release."""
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

from cases import cases
from parsers import parser_version, parsers


def same(x, y):
    """Include Python types, insertion order, negative zero, and all float bits."""
    # Hold one iterator per open container. A recursive generator can exceed
    # Python's recursion limit even for inputs both decoders accept.
    pending = [iter(((x, y),))]
    while pending:
        pair = next(pending[-1], None)
        if pair is None:
            pending.pop()
            continue
        a, b = pair
        if type(a) is not type(b):
            return False
        if isinstance(a, float):
            if a.hex() != b.hex():
                return False
        elif isinstance(a, list):
            if len(a) != len(b):
                return False
            pending.append(zip(a, b))
        elif isinstance(a, dict):
            if list(a) != list(b):
                return False
            pending.append(zip(a.values(), b.values()))
        elif a != b:
            return False
    return True


def timer_for(load, data, fresh, recursive=False):
    """Keep input creation out of the timed region, even for fresh text."""
    env = {"load": load, "data": data}
    arg = "next(items)" if fresh else "data"
    # Pass recursive=True positionally to the bound PySimdjson method.
    # Keep a Python wrapper or functools.partial out of the timed expression.
    statement = f"load({arg}, True)" if recursive else f"load({arg})"
    timer = timeit.Timer(statement, globals=env)
    if not fresh:
        return timer.timeit, sys.maxsize

    raw = data.encode("utf-8")

    def run(n):
        # Keep all copies alive throughout measurement so deallocation
        # of the input itself is excluded. This path is for non-ASCII
        # source only, where reusing one str can cache the UTF-8 encoding.
        copies = [raw.decode("utf-8") for _ in range(n)]
        env["items"] = iter(copies)
        try:
            return timer.timeit(n)
        finally:
            del env["items"]

    return run, max(1, (64 << 20) // (128 + 5 * len(raw)))


def measure(loaders, data, repeat, target, randomizer, fresh=False, reference=json.loads):
    expected = reference(data)
    tests, ns, verified, loops = {}, {}, {}, {}
    for name, load in loaders.items():
        recursive = name == "simdjson-reuse"
        verified[name] = same(load(data, True) if recursive else load(data), expected)
        if not verified[name] and name == "bloodjson":
            raise ValueError("bloodjson disagrees with json.loads on benchmark data")
        timer, limit = timer_for(load, data, fresh, recursive)
        k = 1
        while True:
            t = timer(k)
            if t >= target / 8 or k >= limit:
                break
            k = min(k * 5, limit)
        loops[name] = min(limit, max(1, round(k * target / t)))
        tests[name] = timer
        ns[name] = []
    order = list(tests)
    for _ in range(repeat):
        randomizer.shuffle(order)
        for name in order:
            n = loops[name]
            ns[name].append(tests[name](n) * 1e9 / n)
    return {
        name: dict(median_ns=statistics.median(times), samples_ns=times,
                   loops=loops[name], exact=verified[name])
        for name, times in ns.items()
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--repeat", type=int, default=9)
    cli.add_argument("--ms", type=float, default=30, help="target milliseconds per sample")
    cli.add_argument("--input", choices=["bytes", "str", "both", "fresh-str"], default="both",
                     help="fresh-str measures first use of non-ASCII str objects")
    cli.add_argument("--parsers", nargs="+", help="module names, including json and bloodjson")
    cli.add_argument("--reuse", action="store_true",
                     help="also time reused simdjson.Parser and rapidjson.Decoder with full conversion")
    cli.add_argument("--cases", nargs="+")
    cli.add_argument("--data", type=Path, help="also measure all *.json in this directory")
    cli.add_argument("--cpu", type=int, help="pin to one logical CPU (Linux)")
    cli.add_argument("--order-seed", type=int, default=8259, help="seed for shuffling decoder order")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.repeat < 1 or args.ms <= 0:
        cli.error("--repeat and --ms must be positive")
    if args.cpu is not None:
        os.sched_setaffinity(0, {args.cpu})
    if args.data and not any(args.data.glob("*.json")):
        cli.error("no JSON files in --data")
    loaders = parsers(args.parsers)
    if not {"bloodjson", "json"} <= loaders.keys():
        cli.error("please include bloodjson and json")
    if args.reuse:
        if not {"simdjson", "rapidjson"}.intersection(loaders):
            cli.error("--reuse needs simdjson or rapidjson")
        if "simdjson" in loaders:
            loaders["simdjson-reuse"] = sys.modules["simdjson"].Parser().parse
        if "rapidjson" in loaders:
            loaders["rapidjson-reuse"] = sys.modules["rapidjson"].Decoder()
    rng = random.Random(args.order_seed)
    cpuinfo = Path("/proc/cpuinfo")
    model = platform.processor() or None
    if cpuinfo.is_file():
        model = next((line.split(":", 1)[1].strip() for line in cpuinfo.read_text().splitlines()
                      if line.startswith("model name") and ":" in line), model)
    meta = {
        "python": sys.version,
        "platform": platform.platform(),
        "processor": model,
        "hash_seed": os.environ.get("PYTHONHASHSEED", "random"),
        "order_seed": args.order_seed,
        "json_accelerator": json.scanner.make_scanner.__module__ == "_json",
        "versions": {m: parser_version(m) for m in loaders},
        "repeat": args.repeat, "target_ms": args.ms, "cpu": args.cpu,
    }
    if "simdjson" in loaders:
        mod = sys.modules["simdjson"]
        meta["simdjson"] = {"library": str(mod.VERSION), "implementation": mod.Parser().implementation}
    if "rapidjson" in loaders:
        meta["rapidjson_library"] = sys.modules["rapidjson"].__rapidjson_version__
    print(json.dumps(meta, indent=2))
    rows = []
    kinds = ["bytes", "str"] if args.input == "both" else [args.input]
    for kind in kinds:
        print(f"\n{kind} input, median microseconds per call (* output differs from json)")
        print(f"{'workload':14} {'bytes':>8} " +
              " ".join(f"{m:>{max(11, len(m))}}" for m in loaders) + "   json / bj")
        ratios = []
        for name, raw in cases(args.data):
            if args.cases is not None and name not in args.cases:
                continue
            if kind == "fresh-str" and raw.isascii():
                continue
            data = raw if kind == "bytes" else raw.decode("utf-8")
            gc.collect()
            times = measure(loaders, data, args.repeat, args.ms / 1000, rng, kind == "fresh-str")
            ratio = times["json"]["median_ns"] / times["bloodjson"]["median_ns"]
            row = dict(workload=name, input=kind, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                       times=times, speedup=ratio)
            rows.append(row)
            ratios.append(ratio)
            fields = [f"{m['median_ns']/1000:{max(10, len(key)-1)}.3f}" +
                      (" " if m["exact"] else "*") for key, m in times.items()]
            print(f"{name:14} {len(raw):8} " + " ".join(fields) + f" {ratio:9.2f}x", flush=True)
        if not ratios:
            cli.error("no matching cases")
        print(f"Geometric mean vs json: {statistics.geometric_mean(ratios):.2f}x")
    if args.output:
        args.output.write_text(json.dumps(dict(environment=meta, results=rows), indent=2) + "\n")


if __name__ == "__main__":
    main()
