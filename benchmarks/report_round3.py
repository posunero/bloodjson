"""Verify the recorded timing batches and report paired throughput ratios."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from math import isfinite
from pathlib import Path
from statistics import geometric_mean, median
import tempfile
import zipfile

from fetch_holdout import FILES as HELD_OUT
from replicates import collect

ARCHIVES = Path(__file__).parent / "results" / "round3"
SUITES = ("public", "orjson", "holdout", "full", "fresh", "rotating", "gc", "first", "projection")
MATRIX = tuple(f"cp3{n}/versions" for n in range(10, 16))
ALL = SUITES + MATRIX + ("native", "native-extra")


def unpack(folder, target):
    manifest = folder / "SHA256SUMS.txt"
    if manifest.exists():
        expected = {name: digest for digest, name in
                    (line.split() for line in manifest.read_text().splitlines())}
        actual = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.glob("*.zip")}
        if not actual or expected != actual:
            raise ValueError("archive checksums do not match the manifest")
    for path in sorted(folder.glob("*.zip")):
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                name = Path(member.filename)
                if name.is_absolute() or ".." in name.parts or name.suffix != ".json":
                    raise ValueError(f"unexpected archive path {name}")
                out = target / name
                out.parent.mkdir(parents=True, exist_ok=True)
                with out.open("xb") as f:
                    f.write(archive.read(member))


@contextmanager
def results(folder):
    """Accept either the checked-in archives or a new runner output directory."""
    if any(folder.glob("*.zip")):
        with tempfile.TemporaryDirectory() as tmp:
            unpack(folder, Path(tmp))
            yield Path(tmp)
    else:
        yield folder


def paired(rows, baseline):
    """Pair each decoder with the baseline from the same timing process."""
    by_case = {}
    for run in rows:
        for row in run:
            key = (row["workload"], row["input"])
            by_case.setdefault(key, []).append({m: t["median_ns"] for m, t in row["times"].items()})
    for (name, kind), trials in by_case.items():
        times = {m: median(t[m] for t in trials) for m in trials[0]}
        ratios = {m: [t[m] / t[baseline] for t in trials] for m in times if m != baseline}
        yield dict(name=name, kind=kind, ns=times, samples=ratios,
                   ratio={m: median(values) for m, values in ratios.items()})


def read_native(folder):
    """Pair standalone Blood runs on the same CPU, separate from Python results."""
    files = {label: {p.stem.split("-", 1)[1]: p for p in folder.glob(label + "-*.json")}
             for label in ("old", "new")}
    if not files["old"] or files["old"].keys() != files["new"].keys():
        raise ValueError("need one old and one new native report per run")
    inputs, runs = None, []
    for seed in sorted(files["old"]):
        reports = [json.loads(files[label][seed].read_text()) for label in ("old", "new")]
        if reports[0]["cpu"] != reports[1]["cpu"]:
            raise ValueError("native CPU changed inside a pair")
        for report in reports:
            current = [(r["workload"], r["bytes"], r["sha256"]) for r in report["results"]]
            if (not current or len({name for name, _, _ in current}) != len(current)
                    or (inputs is not None and current != inputs)):
                raise ValueError("native inputs changed or are duplicated")
            inputs = current
            for r in report["results"]:
                samples = r["samples_ns"]
                if (len(samples) != 13 or r["loops"] < 1 or median(samples) != r["median_ns"]
                        or not all(isfinite(t) and t > 0 for t in samples)):
                    raise ValueError("invalid native timing batch")
        runs.append([dict(workload=old["workload"], input="bytes",
                          times={"bloodjson": new, "previous": old})
                     for old, new in zip(reports[0]["results"], reports[1]["results"])])
    return list(paired(runs, "bloodjson"))


def read(root, suite):
    if suite in ("native", "native-extra"):
        rows = read_native(root / suite)
        if suite == "native-extra":
            for row in rows:
                row["kind"] = "held-out" if row["name"] + ".json" in HELD_OUT else "generated"
        return rows
    files = sorted((root / suite).glob("*.json"))
    if not files:
        raise ValueError(f"no reports for {suite}")
    groups = collect(files)
    if len(groups) != 1:
        raise ValueError("compare only one Python version at a time")
    runs = next(iter(groups.values()))
    if suite == "projection":
        expected = [(row["workload"], row["path"]) for row in runs[0]]
        if any([(r["workload"], r["path"]) for r in run] != expected for run in runs[1:]):
            raise ValueError("projection paths changed")
    if any("control" in r["times"] for r in runs[0]):
        hashes = json.loads((files[0].parent.parent / "extensions.json").read_text())
        if hashes["bloodjson"] != hashes["control"] or hashes["previous"] == hashes["bloodjson"]:
            raise ValueError("unexpected binary identities")
    baseline = "bloodjson-extract" if suite == "projection" else "bloodjson"
    return list(paired(runs, baseline))


def summary(rows, other):
    ratios = [row["ratio"][other] for row in rows]
    return geometric_mean(ratios), sum(x > 1 for x in ratios), len(rows)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--data", type=Path, default=ARCHIVES)
    cli.add_argument("--suites", nargs="+", choices=ALL)
    cli.add_argument("--detail", action="store_true", help="show a ratio for every workload")
    cli.add_argument("--unpack", type=Path, help="extract the original JSON reports and exit")
    args = cli.parse_args()
    if args.unpack:
        if not any(args.data.glob("*.zip")):
            cli.error("no timing archives found")
        unpack(args.data, args.unpack)
        return
    print("Other time / bloodjson time. Above 1 favors bloodjson. Counts are lower paired medians.")
    print("Projection times field selection. Native suites time Blood parsing. Other rows time full Python decoding.")
    if args.detail:
        print("Per-case times are baseline medians in microseconds.")
    with results(args.data) as root:
        suites = args.suites or [s for s in ALL if (root / s).is_dir()]
        if not suites:
            cli.error("no timing reports found")
        for suite in suites:
            rows = read(root, suite)
            baseline = "bloodjson-extract" if suite == "projection" else "bloodjson"
            rivals = list(rows[0]["ratio"])
            print(f"\n{suite}, baseline {baseline}")
            width = 54 if args.detail else 22
            print("case".ljust(width), *(m.rjust(17) for m in rivals))
            kinds = list(dict.fromkeys(row["kind"] for row in rows))
            for kind in kinds + (["combined"] if len(kinds) > 1 else []):
                batch = [r for r in rows if kind == "combined" or r["kind"] == kind]
                if args.detail and kind != "combined":
                    for row in batch:
                        print(f"{row['name']:40} {row['ns'][baseline] / 1e3:13.3f}",
                              *(f"{row['ratio'][m]:16.3f}x" for m in rivals))
                cells = []
                for other in rivals:
                    ratio, wins, n = summary(batch, other)
                    cells.append(f"{ratio:.3f}x {wins}/{n}".rjust(17))
                print(kind.ljust(width), *cells)


if __name__ == "__main__":
    main()
