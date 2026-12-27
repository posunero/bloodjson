"""Fetch the 19 additional top-level JSON examples from simdjson-data."""
import argparse
import hashlib
from pathlib import Path
from urllib.request import urlopen

REVISION = "4197c425e857f0ec38e89822fdd0bd9ea21f4daf"
BASE = f"https://raw.githubusercontent.com/simdjson/simdjson-data/{REVISION}/jsonexamples/"
# Every *.json directly under jsonexamples except canada, citm_catalog and
# twitter, already used for development. Pinned lengths and Git blob IDs.
FILES = {
    "apache_builds.json": (127275, "c4a4cf820e3cfec7ffc43d2245497f59348f1a15"),
    "github_events.json": (65132, "e7c13a539759de3946a89e0704fbb09fc336fcd3"),
    "google_maps_api_compact_response.json": (11812, "9368d7346a0b3f67388a669c9217acbe9841ff7c"),
    "google_maps_api_response.json": (26102, "304c63852f37209555447ebc680c88b36d23cb3d"),
    "gsoc-2018.json": (3327831, "fe316970217a39af76a8703c346ef048da1dd5fa"),
    "instruments.json": (220346, "26c3cb0b705aee29ece00d3dcd6eef03958784a9"),
    "marine_ik.json": (2983466, "dfecf9fab6302a42900400702430aec6e7f1a836"),
    "mesh.json": (723597, "53a149db23526534b839caa2ed5c04d58aa5a47a"),
    "mesh.pretty.json": (1577353, "98cef10de0d7c448502d3c39f079d01efb8ade38"),
    "numbers.json": (150124, "af0857f158f45256e6396ab72425c3c7b2687f71"),
    "random.json": (510476, "475d2de98555ac7ea404e49496fc171896f723ed"),
    "repeat.json": (11356, "a5a90e9e0e834e0f775f9d9088114a01bc10aa2a"),
    "semanticscholar-corpus.json": (8593351, "d7abaa5decd2d1b7797cfa665c3be802729db041"),
    "tree-pretty.json": (34556, "12b9680cc0435e484613f9ac45c13696cb6bb8fd"),
    "twitter_api_compact_response.json": (10075, "54c8150d32c2370182f2d4ab6e9b3364fb1929a3"),
    "twitter_api_response.json": (15253, "3196b55a3a9ae84023a350e6e446796ef47d1ec3"),
    "twitter_timeline.json": (42233, "ab1496b1b300b6e0b19aed2cf7180de10cb88797"),
    "twitterescaped.json": (562408, "4325ff7b7647749ffc8f03a906f93e20d0dd0ada"),
    "update-center.json": (533178, "f8cfc08544f912b5f02bb85febdc34d2e673eef4"),
}


def fetch(directory):
    directory.mkdir(exist_ok=True, parents=True)
    for name, (size, blob) in FILES.items():
        path = directory / name
        if path.exists():
            data = path.read_bytes()
        else:
            with urlopen(BASE + name, timeout=90) as response:
                data = response.read(size + 1)
        header = f"blob {size}\0".encode("ascii")
        if len(data) != size or hashlib.sha1(header + data, usedforsecurity=False).hexdigest() != blob:
            raise ValueError(f"length or Git blob mismatch for {name}")
        if not path.exists():
            with path.open("xb") as output:
                output.write(data)
        print(name, len(data), hashlib.sha256(data).hexdigest(), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", nargs="?", type=Path, default=Path("build/holdout"))
    fetch(cli.parse_args().directory)
