"""Check a version comparison in separate processes with identical import names."""
import argparse
import json
import os
from pathlib import Path
import shutil
from statistics import geometric_mean as mean, median
import subprocess
import sys
import tempfile

from replicates import collect
from report_round3 import results


def run(args):
    from run_round3 import ROOT, SEEDS, comparison_packages

    output = args.output.resolve() / "isolated"
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        hashes = comparison_packages(folder, args.previous)
        (output / "extensions.json").write_text(json.dumps(hashes, indent=2) + "\n")
        for label, package in [("old", "previous"), ("new", "control")]:
            shutil.copytree(folder / package, folder / label / "bloodjson")
            (output / label).mkdir()
        cpus = args.cpus or [None]
        pairs = [(seed, cpus[i % len(cpus)]) for i, seed in enumerate(SEEDS)]
        for i, (seed, cpu) in enumerate(pairs * 2):
            # Each CPU/seed combination sees both old-first and new-first.
            for label in (("old", "new") if i % 2 == 0 else ("new", "old")):
                env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONPATH=str(folder / label))
                dest = output / label / f"{i:02}.json"
                cmd = [sys.executable, "benchmarks/bench.py", "--data", "build/fixtures",
                       "--parsers", "bloodjson", "json", "--order-seed", str(seed),
                       "--repeat", "19", "--ms", "25", "--output", str(dest)]
                if cpu is not None:
                    cmd += ["--cpu", str(cpu)]
                print(f"Pair {i}, seed {seed}, CPU {cpu}, {label}", flush=True)
                subprocess.run(cmd, cwd=ROOT, env=env, check=True)


def analyze(root):
    """Use the same case pairing as the in-process runs and an unchanged json control."""
    folder = root / "isolated"
    hashes = json.loads((folder / "extensions.json").read_text())
    if hashes["control"] != hashes["bloodjson"] or hashes["previous"] == hashes["bloodjson"]:
        raise ValueError("unexpected extension identities")
    groups = []
    metadata = []
    for label, version in [("old", "0.2.0"), ("new", "0.3.0")]:
        paths = sorted((folder / label).glob("*.json"))
        if [p.name for p in paths] != [f"{i:02}.json" for i in range(10)]:
            raise ValueError("expected ten runs of each release")
        by_python = collect(paths)
        if len(by_python) != 1:
            raise ValueError("Python version changed")
        groups.append(next(iter(by_python.values())))
        meta = []
        for path in paths:
            env = json.loads(path.read_text())["environment"]
            if (env["versions"]["bloodjson"] != version or set(env["versions"]) != {"bloodjson", "json"}
                    or env["hash_seed"] != str(env["order_seed"])
                    or env["repeat"] != 19 or env["target_ms"] != 25):
                raise ValueError("unexpected decoder version or timing options")
            meta.append(tuple(env[k] for k in ("order_seed", "cpu", "hash_seed", "python",
                                              "repeat", "target_ms", "json_accelerator")))
        metadata.append(meta)
    if metadata[0] != metadata[1] or metadata[0][:5] != metadata[0][5:]:
        raise ValueError("different timing environments")
    if len({item[0] for item in metadata[0]}) != 5:
        raise ValueError("expected five different seeds")
    pairs, ratios = [], {"bloodjson": [], "json": []}
    for i, (old, new) in enumerate(zip(*groups)):
        if len(old) != 36 or identity(old) != identity(new):
            raise ValueError("expected the same 36 workload/input combinations")
        seed, cpu = metadata[0][i][:2]
        stats = dict(seed=seed, cpu=cpu, first="0.2.0" if i % 2 == 0 else "0.3.0")
        for decoder in ratios:
            values = [a["times"][decoder]["median_ns"] / b["times"][decoder]["median_ns"]
                      for a, b in zip(old, new)]
            ratios[decoder].append(values)
            stats[decoder] = mean(values)
        pairs.append(stats)
    medians = {k: [median(case) for case in zip(*runs)] for k, runs in ratios.items()}
    return pairs, medians


def identity(rows):
    return [(r["workload"], r["input"], r["bytes"], r["sha256"]) for r in rows]


def display(root):
    pairs, medians = analyze(root)
    print("Ratios are old process / new process. Both processes use the same stdlib json.")
    print("   seed    CPU    first    bloodjson       json")
    for p in pairs:
        print(f"{p['seed']:7} {str(p['cpu']):>6} {p['first']:>8} "
              f"{p['bloodjson']:11.3f}x {p['json']:9.3f}x")
    for name, values in medians.items():
        print(f"{name} {mean(values):.3f}x, new process faster on "
              f"{sum(v > 1 for v in values)}/{len(values)} cases")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--previous", type=Path, help="trusted wheel for this interpreter")
    source.add_argument("--read", type=Path, help="read an existing results directory")
    cli.add_argument("--cpus", type=int, nargs="+")
    cli.add_argument("--output", type=Path)
    args = cli.parse_args()
    if args.read:
        with results(args.read) as root:
            display(root)
    else:
        if args.output is None:
            cli.error("specify a results directory with --output")
        run(args)
        display(args.output)
