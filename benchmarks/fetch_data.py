"""Fetch the optional nativejson-benchmark or orjson fixtures and check their hashes."""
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

# ijl/orjson 3.13.0 uses a slightly different Canada and adds GitHub events.
# Verify the archive before decompressing, then check the exact timing input.
ORJSON_REVISION = "bd00937c5c46ab20eb5d7fe1cfc034b906c4578f"
ORJSON_BASE = f"https://raw.githubusercontent.com/ijl/orjson/{ORJSON_REVISION}/data/"
ORJSON_FILES = {
    "canada.json": (2251060, "bfbc12b8b6da35cdcc15046304be1739a82a335de17ef9959ea3dd75225467a4"),
    "citm_catalog.json": FILES["citm_catalog.json"],
    "github.json": (55827, "275e688d9081f1528483eccc7d87290957a67768d4413817e30e092a68cb2124"),
    "twitter.json": FILES["twitter.json"],
}
ARCHIVES = {
    "canada.json": "8b8347813288822d1839cba94bdbec370d6d29515447dec3ec8129ed2b950e77",
    "citm_catalog.json": "ce8710fd2de08235d947a909946e79140c39450c72e8fcde93f488011929efd5",
    "github.json": "6f3c83af7cac5b0159ee4eafb4148efec4af730bda256b3fc7d619bb058bfd76",
    "twitter.json": "73e96118c9db8cf5af4f160e21767803842247bf2400282d0ec74f63ac561c3d",
}


def fetch(folder, orjson=False):
    folder.mkdir(exist_ok=True, parents=True)
    files = ORJSON_FILES if orjson else FILES
    for name, (size, digest) in files.items():
        path = folder / name
        if path.exists():
            data = path.read_bytes()
        elif orjson:
            import lzma
            with urlopen(ORJSON_BASE + name + ".xz", timeout=60) as response:
                archive = response.read(1 << 20)
            if hashlib.sha256(archive).hexdigest() != ARCHIVES[name]:
                raise ValueError(f"archive SHA-256 mismatch for {name}.xz")
            data = lzma.decompress(archive)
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
    cli.add_argument("directory", nargs="?", type=Path)
    cli.add_argument("--orjson", action="store_true", help="fetch orjson's four benchmark files")
    args = cli.parse_args()
    default = Path("build/orjson" if args.orjson else "build/fixtures")
    fetch(args.directory or default, args.orjson)
