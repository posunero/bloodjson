"""Fetch the three optional nativejson-benchmark documents and check their hashes."""
import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen

REVISION = "478d5727c2a4048e835a29c65adecc7d795360d5"
BASE = f"https://raw.githubusercontent.com/miloyip/nativejson-benchmark/{REVISION}/data/"
FILES = {
    "canada.json": (2251051, "f83b3b354030d5dd58740c68ac4fecef64cb730a0d12a90362a7f23077f50d78"),
    "citm_catalog.json": (1727204, "a73e7a883f6ea8de113dff59702975e60119b4b58d451d518a929f31c92e2059"),
    "twitter.json": (631514, "a08b769f32b95f426cbc3abafcec65c1a19d3eb544d4ddf320eae142c99efc5d"),
}


def fetch(folder):
    folder.mkdir(exist_ok=True, parents=True)
    for name, (size, digest) in FILES.items():
        path = folder / name
        if path.exists():
            data = path.read_bytes()
        else:
            with urlopen(BASE + name, timeout=60) as response:
                data = response.read(size + 1)
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"length or SHA-256 mismatch for {name}")
        if not path.exists():
            with path.open("xb") as f:
                f.write(data)
        print(f"Verified {path} ({size:,} bytes)")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", nargs="?", type=Path, default=Path("build/fixtures"))
    fetch(cli.parse_args().directory)
