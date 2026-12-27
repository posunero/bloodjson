"""Stress the optimized numeric and repeated-record paths against CPython."""
import argparse
import json
import random
import re
from pathlib import Path

from differential import check, mutate


def verify_scales():
    """Reconstruct the decimal table using only exact integer arithmetic."""
    src = (Path(__file__).resolve().parents[1] / "core" / "numbers.blood").read_text()
    block = src.split("priv const SCALES", 1)[1].split("\n]", 1)[0]
    got = [(int(m, 16), int(e)) for m, e in re.findall(r"\((0x[\da-f]+),\s*(\d+)\)", block)]
    expected = []
    for q in range(-304, 289, 16):
        num, den = 10**max(q, 0), 10**max(-q, 0)
        exponent = num.bit_length() - 1 if q >= 0 else -den.bit_length()
        m = (num << max(0, 63 - exponent)) // (den << max(0, exponent - 63))
        expected.append((m, exponent + 1023))
    if got != expected:
        raise AssertionError("decimal scale table differs from the exact powers of ten")


def decimal(rng):
    size = rng.randrange(1, 20)
    digits = str(rng.randrange(10**(size - 1), 10**size))
    places = rng.randrange(size)
    if places:
        digits = digits[:-places] + "." + digits[-places:]
    q = rng.randrange(-326, 310)
    return rng.choice(["", "-"]) + digits + rng.choice(["e", "E"]) + f"{q + places:+d}"


def coordinate(rng):
    n = rng.randrange(1, 17)
    whole = rng.randrange(10**rng.randrange(1, 4))
    return f"{rng.choice(['', '-'])}{whole}.{rng.randrange(10**n):0{n}d}"


def stress(batches, seed):
    verify_scales()
    rng = random.Random(seed)
    accepted = 0
    for _ in range(batches):
        numbers = ("[" + ",".join(decimal(rng) for _ in range(512)) + "]").encode()
        pairs = ("[" + ",".join(f"[{coordinate(rng)},{coordinate(rng)}]"
                                for _ in range(128)) + "]").encode()
        # Force prefix collisions. Vary escapes, keys, whitespace and the
        # number of nested mutable containers behind the common prefix.
        field = rng.choice(["name", "π", "a\nb", "👋", "\ud800"])
        payload = {"pad": " " * rng.randrange(64, 256), field: [{"ids": [rng.randrange(100)]}]}
        sep = rng.choice([None, 1, 4])
        a = json.dumps(payload, indent=sep).encode()
        payload[field][0]["ids"].append(rng.randrange(100))
        b = json.dumps(payload, indent=sep).encode()
        records = b"[" + b",".join([a, a, b, a, b, b] * 3) + b"]"
        for sample in (numbers, pairs, records):
            if not check(sample):
                raise AssertionError("generated a non-JSON document")
            accepted += check(mutate(sample, rng))
    print("Verified all 38 decimal scale constants.")
    print(f"Matched {512*batches:,} numbers, {128*batches:,} pairs and {18*batches:,} records.")
    print(f"Matched {3*batches:,} mutated documents ({accepted:,} valid), seed {seed}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batches", type=int, default=256)
    parser.add_argument("--seed", type=int, default=31415)
    args = parser.parse_args()
    if args.batches < 1:
        parser.error("--batches must be positive")
    stress(args.batches, args.seed)
