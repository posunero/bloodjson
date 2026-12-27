# bloodjson 0.2.0 performance and conformance

On CPython 3.12.14, bloodjson decoded the three public documents faster than
orjson 3.13.0 from both UTF-8 bytes and Python strings. Across those six cases,
**throughput was 17.2% higher than orjson**, 46.7% higher than
[bloodjson 0.1.0](COMPARISON.md) and 4.634× that of CPython's accelerated
`json`. Both bloodjson interfaces still passed all 283 mandatory JSONTestSuite cases.

## Full decoding on the original documents

The [pinned nativejson-benchmark inputs](benchmarks/fetch_data.py) cover
Canada (2.25 MB of GeoJSON coordinates), CITM (1.73 MB of indented event and
seat data) and Twitter (0.63 MB of multilingual messages). These are the same
three files on which orjson led [the 0.1.0 comparison](COMPARISON.md#public-files).
Here the two bloodjson versions and orjson ran together in the same processes.

Every `loads` call built a complete Python value and released it. The timing
columns show **milliseconds per call**. The last two columns compare
bloodjson 0.2.0 to orjson. A ratio above 1× favors bloodjson. Wins count
the processes in which bloodjson had a lower median time.

| Document | Input | 0.2.0 | 0.1.0 | orjson | stdlib json | Ratio | Wins |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Canada | bytes | 7.940 | 11.659 | 9.519 | 49.591 | 1.229× | 5/5 |
| CITM | bytes | 3.928 | 5.770 | 4.393 | 16.010 | 1.112× | 5/5 |
| Twitter | bytes | 1.763 | 2.353 | 1.984 | 7.113 | 1.123× | 5/5 |
| Canada | str | 7.669 | 11.624 | 9.671 | 49.265 | 1.234× | 5/5 |
| CITM | str | 3.770 | 5.977 | 4.281 | 14.162 | 1.135× | 5/5 |
| Twitter | str | 1.659 | 2.357 | 1.948 | 6.675 | 1.204× | 5/5 |

The [raw data](benchmarks/results/round2/public/) cover five fresh processes,
each on a different logical CPU and with a different Python hash seed and
decoder order. In each process the driver used 31 samples per case and decoder,
targeting 50 ms per sample. Times are medians of the five process medians.
Ratios are the median of five **paired** ratios (orjson time divided by
bloodjson time in the same process), so they can differ slightly from dividing
the displayed times. Summary speedups are equal-weight geometric means of
those per-case ratios. The individual process geometric means ranged from
1.159× to 1.179× against orjson. These are measurements on one VM. CPU load,
allocator, compiler, interpreter and input distribution can all affect the result.

### Fresh Unicode inputs

An existing Python string can already have a cached UTF-8 encoding. For the
two non-ASCII documents, [a second run](benchmarks/results/round2/fresh/)
gave each call its own new `str`. Allocating and decoding the input was outside
the timer. First use of the string inside `loads` was timed. This run used
three processes with 17 samples targeting 40 ms per batch. Canada is ASCII.

| Document | Input | 0.2.0 | 0.1.0 | orjson | stdlib json | Ratio | Wins |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CITM | fresh-str | 5.258 | 7.505 | 5.706 | 13.760 | 1.085× | 3/3 |
| Twitter | fresh-str | 2.948 | 3.936 | 3.189 | 6.593 | 1.085× | 2/3 |

The paired medians favor bloodjson by 8.5% on each document. One of the
three Twitter processes favored orjson (2.836 ms against 2.948 ms).

### Other Python versions

The [version checks](benchmarks/results/round2/versions/) used the same public
documents, both input types, and the same wheel versions for bloodjson and
orjson. Each additional interpreter used three processes with 15 samples
targeting 35 ms. The 3.12 row is the primary run above.

| CPython | vs orjson | Faster cases | Wins across processes |
| --- | ---: | ---: | ---: |
| 3.10.22 | 1.162× | 6/6 | 18/18 |
| 3.11.18 | 1.174× | 6/6 | 17/18 |
| 3.12.14 | 1.172× | 6/6 | 30/30 |
| 3.13.18 | 1.162× | 6/6 | 18/18 |
| 3.14.11 | 1.152× | 6/6 | 18/18 |
| 3.15.3 | 1.134× | 6/6 | 17/18 |

Bloodjson had the lower median in 118 of the 120 process comparisons.
The two exceptions were CITM bytes, once each on 3.11 and 3.15. For example,
on 3.15 the median ratio for CITM bytes was 1.049×, with bloodjson ahead in
two of the three processes.

## The four files used by orjson

We separately measured **bytes** on every [fixture in orjson 3.13.0's
deserialization benchmark](https://github.com/ijl/orjson/blob/bd00937c5c46ab20eb5d7fe1cfc034b906c4578f/bench/data.py).
The GitHub events file adds a fourth workload. The Canada file differs from
the one in nativejson-benchmark. The CITM and Twitter inputs are byte-identical.
These [measurements](benchmarks/results/round2/orjson/) use our five-process
driver with the same settings as the primary run. They are reported separately
to avoid counting overlapping inputs twice.

| Document | Input | 0.2.0 | 0.1.0 | orjson | stdlib json | Ratio | Wins |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Canada | bytes | 7.985 | 11.796 | 9.489 | 49.836 | 1.189× | 5/5 |
| CITM | bytes | 3.795 | 5.603 | 4.343 | 15.612 | 1.123× | 5/5 |
| GitHub | bytes | 0.130 | 0.139 | 0.141 | 0.350 | 1.085× | 5/5 |
| Twitter | bytes | 1.772 | 2.239 | 1.868 | 6.723 | 1.133× | 5/5 |

The geometric mean throughput advantage over orjson was **13.2%**.
GitHub events, a 55,827-byte file with many short field names, was the
closest case. The paired advantage ranged from 8.5% on GitHub to 18.9%
on Canada. All four files favored bloodjson in all five processes.

### First call in a new interpreter

Both bloodjson and [orjson](https://github.com/ijl/orjson/blob/bd00937c5c46ab20eb5d7fe1cfc034b906c4578f/README.md#deserialize)
can retain short keys between calls. To test first-use costs,
[a separate driver](benchmarks/first_load.py) launched a fresh CPython process
for **every** measurement. Each worker imported its decoder, read the
file, ran a collection and disabled cyclic GC. It then timed one call
including result destruction. The driver shuffled decoder
order and used the same 51 hash seeds per file for each decoder. This test
also includes first-use allocation costs, so it covers more than key caching.

[First-call medians](benchmarks/results/round2/first_load.json) in milliseconds,
with the orjson median divided by the bloodjson median.

| Document | bloodjson | orjson | stdlib json | Ratio |
| --- | ---: | ---: | ---: | ---: |
| Canada | 16.986 | 19.902 | 61.930 | 1.172× |
| CITM | 7.027 | 9.881 | 20.785 | 1.406× |
| GitHub | 0.287 | 0.295 | 0.374 | 1.028× |
| Twitter | 3.269 | 3.453 | 8.940 | 1.056× |

Bloodjson had the lower first-call median on all four files. The geometric
mean ratio was 1.157×. The GitHub medians were only 8 µs apart, a small
enough difference that it could reverse on another run.

## Wider comparison

The [36-case run](benchmarks/results/round2/full.json) adds
[15 generated inputs](benchmarks/cases.py) to the original three files and
includes both bytes and existing strings. This was a separate run on CPU 2
with 15 samples targeting 35 ms. Reusing a simdjson parser still requests
all Python values via `parse(data, True)`. For selecting one field, see the
[first release's lazy access comparison](COMPARISON.md#one-field-from-a-large-document).

Ratios are geometric means of the other decoder's median time divided by
bloodjson's. The counts show where bloodjson finished sooner.

| Other decoder | Public files | Faster cases | All inputs | Faster cases |
| --- | ---: | ---: | ---: | ---: |
| bloodjson 0.1.0 | 1.423× | 6/6 | 1.133× | 23/36 |
| json | 4.484× | 6/6 | 3.451× | 36/36 |
| simdjson | 1.739× | 6/6 | 1.806× | 35/36 |
| orjson | 1.145× | 6/6 | 1.163× | 19/36 |
| RapidJSON | 3.880× | 6/6 | 2.966× | 36/36 |
| Reused simdjson | 1.662× | 6/6 | 1.705× | 35/36 |
| Reused RapidJSON | 3.857× | 6/6 | 3.005× | 36/36 |

Bloodjson beat orjson in **19 of 36** cases. Large gains on randomized
boolean/null arrays, long ASCII strings and reused Unicode strings lifted
the geometric mean. The median individual ratio was 1.042×. Orjson led on
both input types for small objects, integer and exponent arrays, short text,
escaped strings, generated sensor records and indented sensor records.
The generated sensor records share a schema, but their contents differ.

Bloodjson 0.1.0 was faster on 13 of the 36 cases, all generated. Its largest
advantage was on the five-byte scalar as a string (0.151 µs vs 0.168 µs).
The new checks and bookkeeping can cost more than they save on tiny
inputs and when records rarely repeat. The only input where simdjson led
was the long Unicode string supplied as bytes.

[Native Blood measurements](benchmarks/results/round2/native.json) time
UTF-8 validation and creation of a borrowed Blood document. They exclude
conversion to Python and are separate from the decoder comparisons.
The native medians were 2.594 ms for Canada, 1.041 ms for CITM and 0.519 ms
for Twitter on the original byte inputs.

## What changed

### Decimal conversion and numeric arrays

[Blood's decimal converter](core/numbers.blood) accumulates
groups of digits and multiplies by scaled powers of ten, keeping the high
64 bits of each product. It uses a table of 38 entries and falls back to
the standard conversion when a rounding interval can touch a midpoint or
the significand or exponent exceeds the fast path's range.
The [array loop](core/parse.blood) can read several
numbers or compact decimal pairs together. It commits a pair only after
verifying both numbers, the comma and the closing bracket. This helps
coordinate arrays like Canada's.

### Repeated objects

[Record reuse](core/records.blood) helps with repeated catalog
entries and nested objects in API responses. A prefix picks at most two
candidates. Only a complete byte match against an already parsed object
at the same depth can skip a subtree. The table holds 256 candidates of
64–16,384 bytes each, recorded as offsets. Failed comparisons have a
cumulative budget of twice the input size. The table lives for one
call. [Blood navigation](core/document.blood) preserves duplicate names
and order. The [Python builder](python/native.c) shares immutable leaves
and copies every mutable container. Reuse stops at depth 16.

### Text and Python values

Vector scans handle runs of spaces after line breaks, short
unescaped ASCII names, and long ASCII spans between non-ASCII sequences.
[UTF-8 validation](core/utf8.blood) still checks continuation bytes across
boundaries. The Python adapter cuts down on repeated resizing of mixed
Unicode strings and builds two-float lists directly.

### Caching short field names

The extension can retain up to 1,024 short unescaped
ASCII field names (64 bytes or fewer) in Python module state. Each lookup
checks at most three slots and compares all bytes. The cache owns just
the names. It never holds the source buffer or any resulting tree.
`bloodjson.clear_key_cache()` releases those references.

## Correctness checks

The [offline corpus](tests/data/README.md) contains 95 required valid and
188 required invalid inputs. Blood, its Python binding and orjson passed
**283/283**. The Blood parser and binding made the same decisions as 0.1.0
on **all 318 files**, including the 35 implementation-defined inputs.
[Per-file outcomes](benchmarks/results/conformance.json) were unchanged.
Bloodjson accepts 21 of those 35 and orjson accepts 6. These cases have no
required outcome. See [format and resource limits](README.md#format-and-resource-limits)
for details on surrogate escapes, integer size, floating-point range and nesting.

- 26 Blood tests passed in release, ASan, UBSan and both guard modes. All
  42 Python tests passed on each of the six standard GIL builds. These include
  [independent rounding tests](tests/test_rounding.py) and checks for
  [malformed near-matches and mutable aliases](tests/test_fast_paths.py).
  Additional [corpus tests](tests/test_corpus.py) move every mandatory input
  through 32 offsets with trailing whitespace (9,056 checks), then exercise
  all 95 valid documents inside repeated objects.
- The [benchmark checks](benchmarks/test_reporting.py) cover the untimed
  comparison of deep trees, paired medians and rejection of inconsistent
  timing reports.
- The [differential run](tools/differential.py) matched CPython on 1,000,000
  inputs (452,232 accepted, 547,768 rejected) with strict UTF-8 and nonstandard
  constants disabled. An instrumented run matched another 125,000 inputs.
  Leak detection was disabled for the embedded CPython sanitizer run.
- The [stress run](tools/stress.py) independently verified all 38 table entries
  using integer arithmetic. It checked 2,097,152 numbers, 524,288 decimal pairs,
  73,728 object records and 12,288 mutated documents against the same reference.

## Reproduce

The host was an Intel Xeon Platinum 8573C VM running Linux x86-64 with
glibc 2.41. Both bloodjson versions were installed from `BLOOD_CPU=generic`
builds with Blood 0.0.24. We used the published orjson 3.13.0,
pysimdjson 8.0.0 (simdjson 5.1.1, Ice Lake AVX-512) and python-rapidjson
1.26 (RapidJSON 1.1.0) wheels. The Python reports record exact interpreter
and package versions, timing samples, batch sizes and input hashes.

Before timing, the [driver](benchmarks/bench.py) checks output values, types,
key order and binary64 results including signed zero against `json.loads`.
Every decoder agreed on the benchmark inputs. The driver warms and calibrates
each decoder, shuffles their order for each sample and uses `timeit`, which
disables cyclic GC during each batch. The timer includes reference-counted
object destruction and excludes file I/O.

Inspect the recorded timings using only Python's standard library.

```sh
out=benchmarks/results/round2
python benchmarks/replicates.py "$out"/public/*.json
python benchmarks/replicates.py --rival previous "$out"/public/*.json
python benchmarks/replicates.py --rival json "$out"/public/*.json
python benchmarks/replicates.py "$out"/fresh/*.json
python benchmarks/replicates.py "$out"/versions/*.json
python benchmarks/replicates.py "$out"/orjson/*.json
python benchmarks/summarize.py "$out/full.json"
python benchmarks/summarize.py "$out/full.json" --cases canada citm_catalog twitter
python benchmarks/summarize.py "$out/first_load.json"
```

For new timings, start from a Git clone with the [build prerequisites](README.md#python).
Install the old package under the name `previous` in a temporary directory
so the two extensions can run side by side. For a comparison without 0.1.0,
skip the temporary installation and omit `previous` from the decoder list.

```sh
export BLOOD_CPU=generic
python -m pip install . -r benchmarks/requirements.txt
base=$(mktemp -d)
mkdir "$base/src"
git archive 2c44934e5d14e86d47afbcb1a784963058aa79baaeda8eac9ccacb95e3cfb5e2 | tar -x -C "$base/src"
python -m pip install --no-deps --target "$base/site" "$base/src"
mv "$base/site/bloodjson" "$base/site/previous"
export PYTHONPATH="$base/site"
python benchmarks/fetch_data.py
python benchmarks/fetch_data.py --orjson
```

Run each invocation sequentially. Change the CPU numbers to available cores,
or omit `--cpu` if your platform lacks affinity support. The first three
seed and CPU pairs were also used on each additional Python version with
`--repeat 15 --ms 35` on the original inputs.

```sh
decoders="bloodjson previous orjson json"
mkdir -p build/results
for pair in 8259:2 27182:3 31415:1 1729:4 65537:0
do
  seed=${pair%:*}
  cpu=${pair#*:}
  export PYTHONHASHSEED="$seed"
  python benchmarks/bench.py --data build/fixtures --cases canada citm_catalog twitter \
    --parsers $decoders --cpu "$cpu" --order-seed "$seed" --repeat 31 --ms 50 \
    --output "build/results/public-$seed.json"
  python benchmarks/bench.py --data build/orjson --cases canada citm_catalog github twitter \
    --input bytes --parsers $decoders --cpu "$cpu" --order-seed "$seed" --repeat 31 --ms 50 \
    --output "build/results/orjson-$seed.json"
  if [ "$seed" = 8259 ] || [ "$seed" = 27182 ] || [ "$seed" = 31415 ]
  then
    python benchmarks/bench.py --data build/fixtures --cases canada citm_catalog twitter \
      --input fresh-str --parsers $decoders --cpu "$cpu" --order-seed "$seed" --repeat 17 --ms 40 \
      --output "build/results/fresh-$seed.json"
  fi
done
python benchmarks/replicates.py build/results/public-*.json
python benchmarks/replicates.py build/results/orjson-*.json
python benchmarks/replicates.py build/results/fresh-*.json

export PYTHONHASHSEED=8259
python benchmarks/bench.py --data build/fixtures --cpu 2 --repeat 15 --ms 35 \
  --parsers bloodjson previous json simdjson orjson rapidjson --reuse --output build/full.json
python benchmarks/first_load.py --data build/orjson --cpu 2 --repeat 51 --seed 8259 \
  --output build/first_load.json
blood build example.main --release --opt 3 -o build/example
blood build example.measure.main --release --opt 3 -o build/measure
python benchmarks/native.py --binary build/measure --cpu 2 --data build/fixtures --output build/native.json
python benchmarks/conformance.py --native build/example --variants --output build/conformance.json
cmp benchmarks/results/conformance.json build/conformance.json
```

The [verification instructions](README.md#verification) cover unit tests,
differential testing and sanitizer checks.
