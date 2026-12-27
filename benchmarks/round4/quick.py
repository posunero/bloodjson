"""Shortened holdout run. See quick.txt for the changes from protocol.txt."""
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import sys

from fetch import files, verify

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bench import measure, same
from parsers import parsers, parser_version

TRIALS = {8259: 2, 27182: 3, 31415: 1, 1729: 4, 65537: 0}


def invalid(text):
    raise ValueError(text)


def containers(value):
    todo, ids = [value], set()
    while todo:
        obj = todo.pop()
        if type(obj) not in (list, dict):
            continue
        if id(obj) in ids:
            raise ValueError("shared mutable values")
        ids.add(id(obj))
        todo.extend(obj if type(obj) is list else obj.values())
    return ids


def run(folder, kind):
    seed = int(os.environ["PYTHONHASHSEED"])
    os.sched_setaffinity(0, {TRIALS[seed]})
    rng = random.Random(seed)
    loaders = parsers(["bloodjson", "previous", "twin", "orjson", "simdjson", "rapidjson", "json"])
    hashes = {k: hashlib.sha256(Path(sys.modules[k]._native.__file__).read_bytes()).hexdigest()
              for k in ("bloodjson", "previous", "twin")}
    assert hashes["bloodjson"] == hashes["twin"] != hashes["previous"]
    assert loaders["bloodjson"] is not loaders["twin"]
    report = dict(seed=seed, cpu=TRIALS[seed], input=kind, repeat=9, target_ms=1,
                  python=sys.version, platform=platform.platform(), binary=hashes,
                  versions={k: parser_version(k) for k in loaders},
                  skipped={}, rejected={}, results={})
    for job in files(folder):
        name = job[0].name
        raw = verify(job)
        try:
            text = raw.decode("utf8")
            expected = json.loads(text, parse_constant=invalid)
        except ValueError as exc:
            report["skipped"][name] = str(exc)
            continue
        arg = text if kind == "str" else raw
        available = {}
        for key, f in loaders.items():
            try:
                obj = f(arg)
            except (ValueError, OverflowError, RecursionError) as exc:
                if key in ("bloodjson", "twin"):
                    raise
                report["rejected"].setdefault(name, {})[key] = str(exc)
                continue
            if key == "bloodjson" and seed == 8259:
                other = f(arg)
                assert same(obj, expected) and same(obj, other)
                assert containers(obj).isdisjoint(containers(other))
                del other
            available[key] = f
            del obj
        del expected
        gc.collect()
        report["results"][name] = measure(available, arg, 9, 0.001, rng)
    return report


if __name__ == "__main__":
    directory, kind, output = sys.argv[1:]
    result = run(Path(directory), kind)
    Path(output).write_text(json.dumps(result, separators=(",", ":")) + "\n")
    print(kind, result["seed"], len(result["results"]), result["skipped"], flush=True)
