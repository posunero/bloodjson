#!/usr/bin/env bash
# Check the Blood parser and CPython adapter together on Linux with Clang.
set -eu
cd "$(dirname "$0")/.."
out="$PWD/build/sanitize"
mkdir -p "$out/bloodjson"
cp python/bloodjson/__init__.py "$out/bloodjson/"
export BLOOD_CPU="${BLOOD_CPU:-generic}"
blood build pybridge --asan --emit staticlib --emit-header "$out/bj.h" --opt 3 -o "$out/lib.a"
headers="$(python -c 'import sysconfig; print(sysconfig.get_path("include"))')"
clang -O2 -g -std=c11 -fPIC -fno-omit-frame-pointer -fvisibility=hidden \
    -fsanitize=address,undefined -fno-sanitize-recover=all -I"$out" -I"$headers" \
    -shared -Wl,--exclude-libs,ALL python/native.c "$out/lib.a" -o "$out/bloodjson/_native.so"
asan="$(clang --print-file-name=libclang_rt.asan.so)"
if [[ ! -f "$asan" ]]; then
    asan="$(clang --print-file-name="libclang_rt.asan-$(uname -m).so")"
fi
if [[ ! -f "$asan" ]]; then
    echo "Install the Clang AddressSanitizer runtime to run this check." >&2
    exit 1
fi
export LD_PRELOAD="$asan" PYTHONPATH="$out" PYTHONMALLOC=malloc
# Plain CPython keeps process-global allocations alive during shutdown.
export ASAN_OPTIONS=detect_leaks=0:abort_on_error=1:strict_string_checks=1
export UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1
python -c 'import bloodjson._native; print("Testing", bloodjson._native.__file__, flush=True)'
python -m unittest discover -s tests
python tools/differential.py --rounds "${1:-12000}" --seed 27182
python tools/stress.py --batches 256 --seed 27182
