"""Run the full-decoding, rotating-message and projection comparisons sequentially."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

import bloodjson

from fetch_holdout import FILES

SEEDS = (8259, 27182, 31415, 1729, 65537)
ROOT = Path(__file__).resolve().parents[1]
PRIMARY = ("public", "orjson", "holdout")
SECONDARY = ("full", "fresh", "rotating", "gc", "projection")
VERSIONS = ("versions",)
DEFAULTS = PRIMARY + SECONDARY + ("first",)
PUBLIC = ["canada", "citm_catalog", "twitter"]
DECODERS = ["bloodjson", "previous", "orjson", "simdjson", "rapidjson", "json", "control"]


def comparison_packages(folder, wheel):
    """Import three independent copies without changing any source or binary."""
    previous = folder / "previous"
    previous.mkdir()
    current = Path(bloodjson.__file__).parent
    control = folder / "control"
    control.mkdir()
    # Only use a trusted wheel built for this interpreter.
    with zipfile.ZipFile(wheel) as z:
        for name in z.namelist():
            entry = Path(name)
            if (entry.parent == Path("bloodjson")
                    and (entry.name == "__init__.py" or entry.suffix in {".so", ".pyd"})):
                (previous / entry.name).write_bytes(z.read(name))
    for file in (current / "__init__.py", Path(bloodjson._native.__file__)):
        shutil.copyfile(file, control / file.name)
    sys.path.insert(0, str(folder))
    try:
        import previous as old
        import control as copy

        if (bloodjson.__version__, old.__version__) != ("0.3.0", "0.2.0"):
            raise ValueError("expected bloodjson 0.3.0 and a previous 0.2.0 wheel")
        if len({module.loads for module in (bloodjson, old, copy)}) != 3:
            raise ValueError("modules must be loaded independently")
        hashes = {label: hashlib.sha256(Path(mod._native.__file__).read_bytes()).hexdigest()
                  for label, mod in [("bloodjson", bloodjson), ("previous", old), ("control", copy)]}
        if hashes["bloodjson"] != hashes["control"] or hashes["previous"] == hashes["bloodjson"]:
            raise ValueError("unexpected extension binary identities")
        print("Extension SHA-256", json.dumps(hashes, sort_keys=True), flush=True)
        return hashes
    finally:
        sys.path.pop(0)


def command(suite, seed, quick):
    if suite == "first":
        return ["first_load.py", "--seed", str(seed), "--repeat", "1" if quick else "31"]
    repeat, ms = (25, 35) if suite in ("public", "orjson") else (19, 25)
    if quick:
        repeat, ms = 1, 1
    timing = ["--order-seed", str(seed), "--repeat", str(repeat), "--ms", str(ms)]
    if suite == "projection":
        return ["projection.py", *timing]
    if suite == "versions":
        return ["bench.py", *timing, "--input", "bytes", "--data", "build/orjson",
                "--cases", *PUBLIC, "github", "--parsers",
                "bloodjson", "previous", "orjson", "json", "control"]
    decoders = ["--parsers", *DECODERS, "--reuse"]
    if suite in ("rotating", "gc"):
        return ["rotating.py", *timing, *decoders, "--gc", "on" if suite == "gc" else "off"]
    files = {
        "public": ["--data", "build/fixtures", "--cases", *PUBLIC],
        "orjson": ["--data", "build/orjson", "--cases", *PUBLIC, "github"],
        "holdout": ["--data", "build/holdout", "--cases", *(Path(n).stem for n in FILES)],
        "full": ["--data", "build/fixtures"],
        "fresh": ["--data", "build/fixtures", "--input", "fresh-str"],
    }
    return ["bench.py", *timing, *decoders, *files[suite]]


def run(args, directory):
    hashes = comparison_packages(directory, args.previous)
    cpus = args.cpus or [None]
    for index, seed in enumerate(SEEDS):
        cpu = cpus[index % len(cpus)]
        env = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONPATH=str(directory))
        for suite in args.suites:
            if index >= (1 if args.quick or suite == "first" else 5 if suite in PRIMARY else 3):
                continue
            script, *params = command(suite, seed, args.quick)
            if cpu is not None:
                params += ["--cpu", str(cpu)]
            dest = args.output / suite / f"{seed}.json"
            if dest.exists():
                raise FileExistsError(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            print(f"\n{suite}, seed {seed}, CPU {cpu}", flush=True)
            subprocess.run([sys.executable, str(ROOT / "benchmarks" / script), *params,
                            "--output", str(dest)], cwd=ROOT, env=env, check=True)
            report = json.loads(dest.read_text())
            if suite == "holdout":
                names = {(x["workload"], x["input"]) for x in report["results"]}
                expected = {(Path(n).stem, kind) for n in FILES for kind in ("bytes", "str")}
                if len(report["results"]) != len(expected) or names != expected:
                    raise ValueError("incomplete holdout measurements")
            if not all(t["exact"] for row in report["results"] for t in row["times"].values()):
                raise ValueError(f"decoder output mismatch in {dest}")
    (args.output / "extensions.json").write_text(json.dumps(hashes, indent=2) + "\n")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--previous", type=Path, required=True, help="trusted 0.2.0 wheel")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--cpus", type=int, nargs="+", help="optional Linux CPU IDs, one per process")
    cli.add_argument("--suites", nargs="+", choices=DEFAULTS + VERSIONS, default=DEFAULTS)
    cli.add_argument("--quick", action="store_true", help="smoke test only, no meaningful timings")
    args = cli.parse_args()
    args.output = args.output.resolve()
    with tempfile.TemporaryDirectory() as temp:
        run(args, Path(temp))


if __name__ == "__main__":
    main()
