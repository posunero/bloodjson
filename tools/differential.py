"""Deterministic differential tests against the RFC subset of CPython json."""
import argparse
import json
import math
import random
import struct

import bloodjson


def invalid_constant(name):
    raise ValueError(name)


def equal(x, y):
    if type(x) is not type(y):
        return False
    if type(x) is float:
        return x.hex() == y.hex()
    if type(x) is list:
        return len(x) == len(y) and all(equal(a, b) for a, b in zip(x, y))
    if type(x) is dict:
        return list(x) == list(y) and all(equal(x[k], y[k]) for k in x)
    return x == y


def check(data):
    # Disable the stdlib's encoding detection and NaN/Infinity extension.
    # Check both entry paths whenever the original bytes are valid UTF-8.
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        try:
            got = bloodjson.loads(data)
        except UnicodeDecodeError:
            return False
        raise AssertionError(f"invalid UTF-8 accepted {data!r}: {got!r}")
    try:
        want = json.loads(text, parse_constant=invalid_constant)
    except ValueError:
        for arg in (data, text):
            try:
                got = bloodjson.loads(arg)
            except ValueError:
                continue
            raise AssertionError(f"unexpected success {arg!r}: {got!r}")
        return False
    for arg in (data, text):
        try:
            got = bloodjson.loads(arg)
        except Exception as exc:
            raise AssertionError(f"unexpected failure {arg!r}: {exc}") from exc
        if not equal(want, got):
            raise AssertionError(f"wrong value {arg!r}: expected {want!r}, got {got!r}")
    return True


def number(rng):
    n = rng.choice([1, 7, 14, 15, 16, 17, 18, 19, 20, 25, 60, 127, 511])
    digits = str(rng.randrange(10 ** (n - 1), 10 ** n))
    k = rng.randrange(n + 1)
    if k == 0:
        value = "0." + digits
    elif k == n:
        value = digits
    else:
        value = digits[:k] + "." + digits[k:]
    exp = rng.choice([rng.randrange(-375, 350), rng.randrange(-29, 28), 0, -324, 308])
    return (rng.choice(["", "-"]) + value + rng.choice(["e", "E"]) + f"{exp:+}").encode()


def document(rng):
    def string():
        alphabet = 'aZ ,:{}[]"\\/\b\f\r\t\n\x00\x1f\x7fÅπ€👋𐀀\U0010ffff'
        return "".join(rng.choices(alphabet, k=rng.choice([0, 2, 7, 14, 31, 64, 137])))

    def value(depth):
        tag = rng.randrange(8 if depth else 6)
        if tag < 2:
            return rng.choice([True, False, None])
        if tag == 2:
            return rng.randrange(-(2**120), 2**120)
        if tag == 3:
            x = struct.unpack("d", rng.randbytes(8))[0]
            return x if math.isfinite(x) else -0.0
        if tag < 6:
            return string()
        if tag == 6:
            return [value(depth - 1) for _ in range(rng.randrange(1, 7))]
        return {string(): value(depth - 1) for _ in range(rng.randrange(1, 7))}

    return json.dumps(value(5), ensure_ascii=rng.choice([False, True]),
                      indent=rng.choice([None, None, 1])).encode()


def mutate(data, rng):
    p = rng.randrange(len(data) + 1)
    token = rng.choice([b"", b"\\", b'"', b"\x00", b"\t", b"--", b"1e+", b"]",
                        b"false", b",", b"\\u0001", b"\\uDEAD", rng.randbytes(rng.randrange(1, 6))])
    return data[:p] + token + data[p + rng.randrange(4):]


def run(rounds, seed=8259):
    rng = random.Random(seed)
    accepted = 0
    for _ in range(rounds):
        data = document(rng)
        numeric = number(rng)
        for raw in (data, numeric, mutate(data, rng), mutate(numeric, rng), rng.randbytes(rng.randrange(90))):
            accepted += check(raw)
    return accepted, 5 * rounds - accepted


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=8259)
    options = parser.parse_args()
    good, bad = run(options.rounds, options.seed)
    print(f"Matched {good + bad:,} inputs ({good:,} accepted, {bad:,} rejected), seed {options.seed}")
