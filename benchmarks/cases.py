"""Deterministic inputs for full deserialization, generated outside the timer."""
import json
import random
from pathlib import Path


def encode(value, **options):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), **options).encode()


def cases(directory: Path | None = None):
    yield "scalar", b"12345"
    yield "small", b'{"id":17,"status":"ok","price":19.95,"labels":["a","b"],"live":true}'
    yield "integers", encode([i * 1777 - 2000000 for i in range(10_000)])
    yield "decimals", encode([(i * 7919 % 7919999 - 70000) / 100.0 for i in range(10_000)])
    yield "exponents", ("[" + ",".join(f"{i}.123456789e{(i % 520)-260:+d}"
                                      for i in range(1, 5001)) + "]").encode()
    yield "literals", encode([True, False, None, True, None] * 2000)
    rng = random.Random(8259)
    yield "random_flags", encode(rng.choices([True, False, None], k=10_000))
    yield "short_text", encode(["", "a", "é", "two", "七", "label", "👉"] * 1000)
    yield "long_unicode", encode("à🎨さÎ9" * 18_000)
    yield "ascii", encode([f"line {i} " + "abcdefghijklmnopqrstuvwxyz012345" * 8 for i in range(600)])
    yield "unicode", encode([f"café {i} 東京 🐦 Καλημέρα 🚀" for i in range(1800)])
    yield "escaped", json.dumps(['"path"\\row:\n\t雪 🐍' for _ in range(1800)],
                                  separators=(",", ":")).encode()
    rows = [{"id": i, "name": f"sensor-{i}", "active": i % 3 == 0,
             "samples": [i, i / 4, None], "unit": "ms"} for i in range(1000)]
    yield "records", encode(rows)
    yield "pretty", json.dumps({"data": rows, "count": len(rows)}, indent=2).encode()
    yield "unique_keys", encode({f"field_{i:05}": i for i in range(2500)})
    if directory is not None:
        for path in sorted(directory.glob("*.json")):
            yield path.stem, path.read_bytes()
