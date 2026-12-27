"""Fetch or verify the pinned files for the fourth comparison."""
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


def files(directory):
    meta = json.loads(Path(__file__).with_name("inputs.json").read_bytes())
    for group, spec in meta.items():
        base = "/".join(spec[k] for k in ("repository", "revision", "directory"))
        for name, (size, blob) in spec["files"].items():
            url = "https://raw.githubusercontent.com/" + base + "/" + quote(name)
            yield directory / (group + "__" + name), size, blob, url


def verify(job):
    path, size, blob, url = job
    if path.exists():
        data = path.read_bytes()
    else:
        with urlopen(url, timeout=30) as response:
            data = response.read(size + 1)
    actual = hashlib.sha1(f"blob {size}\0".encode() + data).hexdigest()
    if len(data) != size or actual != blob:
        raise ValueError(f"unexpected file at {url}")
    if not path.exists():
        path.write_bytes(data)
    return data


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(8) as pool:
        jobs = {pool.submit(verify, job): job[0] for job in files(folder)}
        errors = 0
        for future, name in jobs.items():
            if future.exception():
                print(name.name, future.exception(), flush=True)
                errors += 1
    print(f"{len(jobs) - errors}/{len(jobs)} verified")
    sys.exit(bool(errors))
