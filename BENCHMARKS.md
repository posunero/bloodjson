# bloodjson 0.1.0 performance and conformance

For the latest release, see the [0.2.0 optimization report](OPTIMIZATION.md).

This report covers the first seven-decoder run and the optimization work.
The [follow-up comparison](COMPARISON.md) adds pysimdjson, reused decoders
and single-field reads. Each report uses its own recorded timings.

**CPython 3.12.14** on Linux x86-64, using the generic CPU build. In the primary
run `bloodjson.loads` beat the C-accelerated `json.loads` in **36 of 36**
comparisons. Across 18 inputs, the geometric mean speedup was
**2.99× for bytes** and **2.98× for reused text**.
The smallest speedup over `json` was 1.51×.
The three public documents averaged 3.08× across both input types.

New non-ASCII strings cost more to decode than reused ones.
The [fresh-text run](#fresh-text) averaged **1.63×** over `json` on
the five inputs containing non-ASCII bytes.

## Comparisons with Python decoders

Ratios are the other decoder's median time divided by bloodjson's median time,
combined using an equally weighted geometric mean. Higher than 1× favors
bloodjson. The last column counts the individual inputs where bloodjson
finished sooner. All decoders produced matching Python values on these workloads.

| Compared with | Bytes | Reused str | Both | Faster cases for bloodjson |
| --- | ---: | ---: | ---: | ---: |
| json (stdlib) | 2.99× | 2.98× | 2.99× | 36/36 |
| simplejson 4.3.0 | 2.85× | 2.75× | 2.80× | 35/36 |
| ujson 6.1.0 | 1.36× | 1.73× | 1.53× | 28/36 |
| orjson 3.13.0 | 0.97× | 1.07× | 1.02× | 10/36 |
| python-rapidjson 1.26 | 2.63× | 2.62× | 2.63× | 36/36 |
| msgspec 0.23.0 | 1.11× | 1.28× | 1.20× | 19/36 |

Specialized decoders led on several workloads. In particular, `orjson` was
faster in 26 of 36 cases, including all six public-document comparisons.
Large gains on ASCII strings and arrays of booleans and nulls account for
much of bloodjson's overall ratio against `orjson`. Small differences can
move with CPU scheduling and memory allocation.

## JSONTestSuite

Both the standalone Blood CLI and the CPython extension passed all **283**
mandatory tests. The corpus has 95 documents that must be accepted, 188 that
must be rejected and 35 implementation-defined cases. The last group is
shown separately and does not affect the score.

| Decoder | Accepted valid | Rejected invalid | Mandatory | Optional accepted |
| --- | ---: | ---: | ---: | ---: |
| Blood CLI | 95/95 | 188/188 | 283/283 | 21/35 |
| bloodjson.loads | 95/95 | 188/188 | 283/283 | 21/35 |
| json (stdlib) | 95/95 | 185/188 | 280/283 | 26/35 |
| simplejson 4.3.0 | 95/95 | 188/188 | 283/283 | 22/35 |
| ujson 6.1.0 | 95/95 | 172/188 | 267/283 | 22/35 |
| orjson 3.13.0 | 95/95 | 188/188 | 283/283 | 6/35 |
| pysimdjson 8.0.0 | 95/95 | 188/188 | 283/283 | 4/35 |
| python-rapidjson 1.26 | 95/95 | 183/188 | 278/283 | 6/35 |
| python-rapidjson 1.26 with `allow_nan=False` | 95/95 | 188/188 | 283/283 | 6/35 |
| msgspec 0.23.0 | 95/95 | 188/188 | 283/283 | 6/35 |

The scripts pass the original file bytes to each decoder using its defaults
unless the table names an option.
CPython's `json` accepts the three non-JSON constants `NaN`, `Infinity` and
`-Infinity`. Blood rejects them. The five optional decisions where the
two differ involve UTF-16, a byte-order mark or an invalid UTF-8 encoding of
a surrogate. The [corpus provenance](tests/data/README.md),
[per-file decisions](benchmarks/results/conformance.json) and
[format limits](README.md#format-and-resource-limits) are included.

The native suite passed 19 tests in release, AddressSanitizer,
UndefinedBehaviorSanitizer and both guard modes. All 24 Python tests passed
on each of the six installed wheels. The tests cover every Unicode scalar,
each UTF-16 escape unit in isolation and 12,294 independently constructed
binary64 rounding cases. The UTF-8 tests exercise all two-byte combinations
at seven offsets and mutate multibyte sequences across SIMD boundaries.

On CPython 3.12, the differential test matched **1,000,000 inputs**
(452,232 accepted and 547,768 rejected, seed 8259). The reference decodes
UTF-8 strictly and disables `json`'s nonstandard constants. The comparison
checks both bytes and text when a text representation exists. A second pass
under sanitizers matched 125,000 more inputs with seed 27182. Leak detection
was disabled in the embedded CPython sanitizer run.

## Timings by workload

Each time is the median **microseconds per full Python decode**, including
object construction and release. Sizes are UTF-8 bytes. The last column uses
`json` as the reference. Input construction, disk I/O and verification are
outside the timed region.

### Bytes

| Input | Bytes | bloodjson | json | simplejson | ujson | orjson | rapidjson | msgspec | vs json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| scalar | 5 | 0.137 | 1.679 | 1.482 | 0.127 | 0.147 | 0.339 | 0.069 | 12.29× |
| small | 68 | 0.721 | 2.625 | 2.411 | 0.690 | 0.514 | 1.164 | 0.417 | 3.64× |
| integers | 83,122 | 309.7 | 793.8 | 1,190.4 | 349.3 | 246.4 | 789.7 | 301.1 | 2.56× |
| decimals | 87,492 | 322.4 | 924.5 | 989.5 | 725.0 | 258.8 | 723.3 | 332.9 | 2.87× |
| exponents | 96,753 | 314.4 | 1,981.8 | 2,201.5 | 606.3 | 185.2 | 1,978.1 | 229.0 | 6.30× |
| literals | 52,001 | 62.6 | 159.7 | 172.8 | 111.4 | 82.9 | 160.1 | 92.0 | 2.55× |
| random_flags | 53,303 | 64.0 | 271.0 | 300.8 | 193.1 | 285.6 | 291.6 | 196.7 | 4.24× |
| short_text | 39,001 | 251.7 | 513.4 | 337.9 | 216.5 | 224.7 | 532.2 | 329.1 | 2.04× |
| long_unicode | 216,002 | 401.8 | 606.8 | 382.3 | 261.4 | 376.2 | 908.6 | 377.7 | 1.51× |
| ascii | 160,691 | 49.5 | 295.1 | 212.9 | 298.8 | 112.4 | 234.7 | 105.1 | 5.96× |
| unicode | 83,491 | 204.6 | 429.8 | 285.6 | 183.4 | 165.9 | 737.7 | 407.1 | 2.10× |
| escaped | 72,001 | 263.7 | 493.0 | 735.0 | 188.1 | 161.1 | 365.5 | 384.7 | 1.87× |
| records | 84,397 | 474.0 | 959.1 | 1,038.0 | 620.2 | 392.1 | 940.8 | 437.6 | 2.02× |
| pretty | 168,431 | 541.8 | 1,029.9 | 1,153.9 | 698.1 | 444.3 | 1,050.5 | 514.6 | 1.90× |
| unique_keys | 46,391 | 292.4 | 497.8 | 616.3 | 313.7 | 307.7 | 474.8 | 314.6 | 1.70× |
| canada | 2,251,051 | 10,385.6 | 41,729.5 | 47,727.8 | 17,596.9 | 7,900.8 | 47,815.3 | 9,611.1 | 4.02× |
| citm_catalog | 1,727,204 | 5,374.0 | 14,564.8 | 10,130.8 | 5,710.3 | 4,248.9 | 12,140.2 | 5,204.9 | 2.71× |
| twitter | 631,514 | 1,790.9 | 5,830.4 | 3,956.1 | 2,697.8 | 1,517.5 | 5,277.6 | 1,967.6 | 3.26× |

### Reused text

| Input | Bytes | bloodjson | json | simplejson | ujson | orjson | rapidjson | msgspec | vs json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| scalar | 5 | 0.127 | 1.037 | 1.233 | 0.360 | 0.121 | 0.249 | 0.057 | 8.15× |
| small | 68 | 0.684 | 1.967 | 2.190 | 1.001 | 0.505 | 1.059 | 0.418 | 2.88× |
| integers | 83,122 | 309.6 | 830.3 | 1,155.2 | 381.0 | 247.7 | 773.6 | 306.6 | 2.68× |
| decimals | 87,492 | 311.6 | 917.2 | 962.2 | 695.3 | 253.6 | 757.6 | 366.0 | 2.94× |
| exponents | 96,753 | 325.8 | 2,091.7 | 2,126.8 | 668.1 | 187.9 | 2,053.2 | 243.1 | 6.42× |
| literals | 52,001 | 65.5 | 165.3 | 174.7 | 123.3 | 83.6 | 158.3 | 104.1 | 2.52× |
| random_flags | 53,303 | 64.7 | 257.3 | 308.7 | 205.7 | 299.8 | 310.2 | 208.1 | 3.98× |
| short_text | 39,001 | 241.9 | 480.8 | 290.5 | 231.7 | 229.6 | 428.7 | 362.4 | 1.99× |
| long_unicode | 216,002 | 81.5 | 346.4 | 107.5 | 295.8 | 391.4 | 528.5 | 409.9 | 4.25× |
| ascii | 160,691 | 50.5 | 298.5 | 212.5 | 318.8 | 115.6 | 227.9 | 109.4 | 5.91× |
| unicode | 83,491 | 134.6 | 298.2 | 150.6 | 193.7 | 165.5 | 509.2 | 434.3 | 2.22× |
| escaped | 72,001 | 280.4 | 523.9 | 796.5 | 207.1 | 175.3 | 393.8 | 416.0 | 1.87× |
| records | 84,397 | 507.0 | 957.6 | 1,116.8 | 720.6 | 434.3 | 1,012.7 | 462.8 | 1.89× |
| pretty | 168,431 | 589.5 | 1,071.0 | 1,181.9 | 733.9 | 458.2 | 1,105.3 | 562.1 | 1.82× |
| unique_keys | 46,391 | 306.8 | 534.7 | 635.8 | 327.8 | 304.6 | 481.1 | 341.0 | 1.74× |
| canada | 2,251,051 | 15,087.5 | 51,555.5 | 59,360.2 | 24,186.2 | 10,428.3 | 62,319.2 | 13,295.6 | 3.42× |
| citm_catalog | 1,727,204 | 4,854.5 | 11,896.9 | 8,607.7 | 5,747.4 | 3,511.8 | 7,647.1 | 4,781.7 | 2.45× |
| twitter | 631,514 | 1,815.9 | 5,202.7 | 3,630.2 | 2,892.2 | 1,533.9 | 4,437.9 | 2,065.1 | 2.87× |

### Fresh text

A new Python string can require conversion to UTF-8 on first use. This
separate test creates a batch of distinct strings by decoding the source
bytes before starting the timer. Every decoder sees a new string on every
call. The timed expression includes one iterator step. Batch size is capped
to limit temporary storage. ASCII inputs are excluded because they have no
separate UTF-8 representation in CPython.

| Input | Bytes | bloodjson | json | simplejson | ujson | orjson | rapidjson | msgspec | vs json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| short_text | 39,001 | 302.7 | 477.1 | 303.3 | 289.4 | 286.3 | 497.3 | 401.7 | 1.58× |
| long_unicode | 216,002 | 238.1 | 358.7 | 116.8 | 440.2 | 562.6 | 703.7 | 590.2 | 1.51× |
| unicode | 83,491 | 231.1 | 300.4 | 165.2 | 281.0 | 266.2 | 610.7 | 536.5 | 1.30× |
| citm_catalog | 1,727,204 | 6,163.8 | 11,863.3 | 8,201.2 | 6,303.0 | 4,682.3 | 8,339.5 | 5,957.7 | 1.92× |
| twitter | 631,514 | 2,606.5 | 4,995.0 | 3,503.4 | 3,496.4 | 2,374.2 | 4,815.9 | 2,801.8 | 1.92× |

## CPython version check

A shorter, independent run compared each installed Linux wheel with that
interpreter's accelerated `json.loads`. Each run used seven samples targeting
20 ms on the same 18 workloads, for both bytes and reused text.
[Raw measurements](benchmarks/results/versions/) include every timing.

| CPython | Bytes | Reused str | Faster cases for bloodjson |
| --- | ---: | ---: | ---: |
| 3.10.22 | 2.74× | 2.48× | 36/36 |
| 3.11.18 | 3.14× | 3.12× | 36/36 |
| 3.12.14 | 2.98× | 3.07× | 36/36 |
| 3.13.18 | 3.08× | 3.06× | 36/36 |
| 3.14.11 | 3.02× | 3.04× | 36/36 |
| 3.15.3 | 3.10× | 3.12× | 36/36 |

## Optimization work

The [initial decoder](benchmarks/initial.zip) and release were compiled with
the same generic CPU setting and optimization level, then timed in shuffled
order within one process. The release averaged **1.73×** the
initial speed over 36 comparisons and improved 31 of them.
Eleven samples targeted 25 ms each. Ratios below 1× are regressions in
this comparison. The [recorded samples](benchmarks/results/optimization.json)
include all workloads.

- Blood scans 32 bytes at once for string boundaries and checks UTF-8 in
  overlapping blocks. Text from CPython's strict UTF-8 encoder skips a
  duplicate validation pass.
- A compact token array holds container sizes and subtree ends. A bounded
  allocation estimate reduces growth. Adjacent literals in arrays use a
  dedicated loop, and unescaped strings borrow the input.
- Common decimal fractions use a single division with exactly representable
  operands. Other decimal and exponent forms go through Blood's binary64
  conversion after grammar validation.
- The adapter preallocates lists and large dictionaries, fills flat arrays
  in one loop and reuses repeated object names via a bounded per-call cache.
  It never caches decoded documents.

| Input | Bytes vs initial | Reused str vs initial |
| --- | ---: | ---: |
| scalar | 0.89× | 0.85× |
| small | 0.96× | 1.06× |
| integers | 1.13× | 0.98× |
| decimals | 1.32× | 1.37× |
| exponents | 1.06× | 1.07× |
| literals | 2.06× | 2.15× |
| random_flags | 5.62× | 5.56× |
| short_text | 1.68× | 1.99× |
| long_unicode | 1.72× | 9.44× |
| ascii | 4.31× | 4.60× |
| unicode | 2.81× | 4.45× |
| escaped | 1.64× | 1.53× |
| records | 1.47× | 1.53× |
| pretty | 1.35× | 1.31× |
| unique_keys | 1.31× | 1.18× |
| canada | 0.95× | 1.04× |
| citm_catalog | 1.25× | 1.20× |
| twitter | 2.18× | 2.26× |

## Native Blood

These figures isolate the library's own work. The standalone program reads
the input once, validates the bytes, creates a Blood document, observes its
token count and releases the document on every iteration. It takes 13
samples targeting 40 ms each. There is no Python conversion in this
measurement. Throughput uses decimal megabytes. The public inputs below
are a subset of the [native results for all 18 inputs](benchmarks/results/native.json).

| Document | Median ms | MB/s |
| --- | ---: | ---: |
| canada | 5.308 | 424.1 |
| citm_catalog | 2.201 | 784.8 |
| twitter | 0.651 | 970.5 |

## Environment and method

- Linux x86-64, glibc 2.41, Intel Xeon Platinum 8573C virtual CPU, pinned to
  logical CPU 2. Blood 0.0.24, Clang 21.1.5, `-O3`, `BLOOD_CPU=generic`.
  The primary CPython 3.12.14 run used the installed extension and the
  standard library's `_json` accelerator. Results are specific to this host.
- All seven decoders used their defaults on the same inputs. The driver
  calls `loads` or `msgspec.json.decode`. It verifies exact types, dictionary
  order, values and binary64 results including negative zero against `json`
  before timing. These fixtures contain no nonstandard constants.
- `timeit` disables cyclic garbage collection during each batch. Reference
  counts still release results. After calibration, the driver shuffles
  decoder order for 13 samples targeting 40 ms per decoder and case. Slow
  cases still receive at least one call per sample. The primary run reuses
  the input object. The [primary](benchmarks/results/timings.json) and
  [fresh](benchmarks/results/fresh.json) raw data include per-sample times,
  loop counts and input SHA-256 hashes.
- [Fifteen generated inputs](benchmarks/cases.py) exercise tiny values,
  numbers, literals, strings, compact and indented records, and unique keys.
  [Three public files](https://github.com/miloyip/nativejson-benchmark/tree/478d5727c2a4048e835a29c65adecc7d795360d5/data)
  cover GeoJSON coordinates, a catalog and multilingual tweets. The optional
  downloader verifies the exact file lengths and hashes.

## Reproduce

From the source root, install bloodjson as described in the [README](README.md).
Use a CPU allowed on your machine or omit `--cpu 2`. The extra decoders and
public fixtures are optional. For an offline comparison against the standard
library, run `python benchmarks/bench.py --parsers bloodjson json`.

```sh
python -m pip install -r benchmarks/requirements.txt
python benchmarks/fetch_data.py build/fixtures
export PYTHONHASHSEED=8259 BLOOD_CPU=generic
blood build example.main --release --opt 3 -o build/example
blood build example.measure.main --release --opt 3 -o build/measure
python benchmarks/conformance.py --native build/example --variants --output build/conformance.json
decoders="bloodjson json simplejson ujson orjson rapidjson msgspec"
python benchmarks/bench.py --cpu 2 --repeat 13 --ms 40 --data build/fixtures --parsers $decoders --output build/timings.json
python benchmarks/bench.py --cpu 2 --repeat 13 --ms 40 --input fresh-str --data build/fixtures --parsers $decoders --output build/fresh.json
python benchmarks/native.py --cpu 2 --data build/fixtures --output build/native.json
python benchmarks/bench.py --cpu 2 --repeat 7 --ms 20 --data build/fixtures --parsers bloodjson json
```

To check the optimization comparison, use a separate build of the archived
initial sources. This optional step requires `setuptools` in the current
Python environment. The frozen module is named `baseline` for comparison.

```sh
python -m zipfile -e benchmarks/initial.zip build/initial
(cd build/initial && python setup.py build_ext --inplace)
PYTHONPATH=build/initial python benchmarks/bench.py --cpu 2 --repeat 11 --ms 25 \
  --data build/fixtures --parsers bloodjson baseline json --output build/optimization.json
```
