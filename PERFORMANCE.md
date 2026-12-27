# Performance and correctness in bloodjson 0.3.0

On CPython 3.12.14, bloodjson decoded the three nativejson-benchmark files at
**1.161×** orjson's throughput across bytes and text. On 19 files held out
during development, the ratio was **1.008×**. Bloodjson took less time on
**13 of 38** held-out cases. The median case ratio was 0.958×.
On changing messages with cyclic GC enabled, the ratio was **0.877×**.

The change from 0.2.0 was **1.002×** on the three familiar files,
**1.051×** on the held-out set and **1.047×** on the changing
messages with GC enabled. The first change is smaller than the observed
variation between two copies of the same binary. All measurements of
the Python APIs used one machine.

[Full decoding](#full-python-decoding) · [Field lookup](#selecting-one-field-or-subtree) ·
[Native Blood](#blood-without-python) · [Memory](#peak-process-memory) ·
[Changes](#what-changed) · [Correctness](#correctness) ·
[Reproduction](#reproduce-the-results)

## Full Python decoding

Each cell gives **other decoder time / bloodjson 0.3.0 time** and the number
of cases where bloodjson took less time. **Above 1 favors bloodjson**.
A case is one workload and input type. For each process, divide the other
decoder's median time by bloodjson's median time on that case. Take the
median of those ratios across processes, then the geometric mean across
cases. A small win still counts as a win here, even if the difference is
within measurement noise.

| Suite | 0.2.0 | orjson | pysimdjson | python-rapidjson | json |
| --- | ---: | ---: | ---: | ---: | ---: |
| nativejson-benchmark | 1.002× (3/6) | 1.161× (6/6) | 1.730× (6/6) | 3.864× (6/6) | 4.535× (6/6) |
| orjson files | 1.027× (7/8) | 1.174× (8/8) | 1.790× (8/8) | 3.636× (8/8) | 4.003× (8/8) |
| Held-out files | 1.051× (29/38) | 1.008× (13/38) | 1.445× (36/38) | 2.397× (38/38) | 2.631× (38/38) |
| Original mixed suite | 1.048× (30/36) | 1.170× (17/36) | 1.820× (34/36) | 3.011× (36/36) | 3.454× (36/36) |
| Fresh non-ASCII `str` | 0.999× (2/5) | 1.226× (5/5) | 1.659× (5/5) | 2.130× (5/5) | 1.776× (5/5) |
| Changing messages, GC off | 1.072× (4/5) | 0.878× (1/5) | 1.450× (5/5) | 2.077× (5/5) | 2.605× (5/5) |
| Changing messages, GC on | 1.047× (5/5) | 0.877× (1/5) | 1.433× (5/5) | 2.050× (5/5) | 2.573× (5/5) |

The first table uses each library's `loads`. Reusing a parser can change
the comparison. The second table includes `simdjson.Parser().parse(data, True)`
and `rapidjson.Decoder()` with the instance created outside the timer.
All of these calls produce full Python trees. The control is a second,
independently imported copy of the **same 0.3.0 binary**.

| Suite | Reused pysimdjson | Reused RapidJSON | Control ratio | Control gap | 0.2.0 range | orjson range |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| nativejson-benchmark | 1.701× (6/6) | 3.813× (6/6) | 0.994× | 2.1% | 0.990–1.040× | 1.146–1.174× |
| orjson files | 1.766× (8/8) | 3.631× (8/8) | 1.002× | 1.7% | 1.016–1.049× | 1.158–1.217× |
| Held-out files | 1.432× (36/38) | 2.404× (38/38) | 0.994× | 2.0% | 1.030–1.055× | 0.995–1.014× |
| Original mixed suite | 1.720× (35/36) | 3.028× (36/36) | 1.000× | 2.1% | 1.025–1.225× | 1.168–1.173× |
| Fresh non-ASCII `str` | 1.654× (5/5) | 2.109× (5/5) | 0.999× | 1.3% | 0.990–1.032× | 1.173–1.233× |
| Changing messages, GC off | 1.284× (4/5) | 2.121× (5/5) | 0.986× | 0.8% | 1.057–1.082× | 0.878–0.890× |
| Changing messages, GC on | 1.295× (5/5) | 2.068× (5/5) | 1.002× | 1.1% | 1.030–1.061× | 0.868–0.889× |

The control gap is the median absolute multiplicative difference between
the copies across cases, using `max(ratio, 1/ratio) - 1`. The ranges give
the minimum and maximum suite means from individual processes. They show
variation across CPUs, run order and hash seeds. Neither measure is a
confidence interval.

In the mixed suite the median case ratio against orjson was
0.992×. The large gains for randomized literals and long
Unicode text lift the mean. The formatted records and escape-heavy strings
favor orjson. This suite also showed an unusual 0.2.0 run, examined
[separately below](#separate-process-check).

### Familiar files

Median time per call in milliseconds. The last column counts processes
with lower bloodjson time than orjson. Time columns are medians of process
medians, so dividing two rounded columns can give a different ratio.

| Source | Document | Input | 0.2.0 ms | 0.3.0 ms | orjson ms | vs orjson | Runs |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| nativejson | canada | bytes | 7.323 | 7.181 | 9.293 | 1.197× | 5/5 |
| nativejson | citm_catalog | bytes | 3.507 | 3.340 | 3.818 | 1.113× | 5/5 |
| nativejson | twitter | bytes | 1.644 | 1.633 | 1.743 | 1.125× | 5/5 |
| nativejson | canada | str | 6.947 | 7.137 | 8.792 | 1.229× | 5/5 |
| nativejson | citm_catalog | str | 3.474 | 3.392 | 3.935 | 1.161× | 5/5 |
| nativejson | twitter | str | 1.429 | 1.442 | 1.711 | 1.148× | 5/5 |
| orjson | canada | bytes | 8.228 | 7.570 | 10.307 | 1.227× | 5/5 |
| orjson | citm_catalog | bytes | 3.442 | 3.366 | 3.933 | 1.169× | 5/5 |
| orjson | github | bytes | 0.127 | 0.118 | 0.134 | 1.124× | 5/5 |
| orjson | twitter | bytes | 1.586 | 1.509 | 1.794 | 1.135× | 5/5 |
| orjson | canada | str | 7.181 | 7.118 | 8.350 | 1.244× | 5/5 |
| orjson | citm_catalog | str | 3.288 | 3.345 | 3.731 | 1.167× | 5/5 |
| orjson | github | str | 0.118 | 0.121 | 0.126 | 1.110× | 5/5 |
| orjson | twitter | str | 1.499 | 1.570 | 1.933 | 1.228× | 5/5 |

The [orjson files](benchmarks/fetch_data.py) reuse the same Twitter and
CITM payloads, have a slightly different Canada, and add GitHub. The
original mixed suite combines the three nativejson files and 15
[generated workloads](benchmarks/cases.py). These suites overlap, so
there is no pooled score.

### Files held out during development

The set covers all 19 other top-level `*.json` files in
[simdjson-data/jsonexamples](https://github.com/simdjson/simdjson-data/tree/4197c425e857f0ec38e89822fdd0bd9ea21f4daf/jsonexamples).
The [fetcher](benchmarks/fetch_holdout.py) verifies byte lengths and Git blob IDs.
It omits Canada, CITM and Twitter, which were already in use.
Some files are synthetic, and some are compact and indented versions of
similar data. Each file and input type has equal weight.

Each time below is for 0.3.0 in microseconds. Ratios compare to the
other implementation for the same file and input type.

| File stem | Bytes µs | vs 0.2.0 | vs orjson | Text µs | vs 0.2.0 | vs orjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `apache_builds` | 345.28 | 0.983× | 0.855× | 353.25 | 1.056× | 0.869× |
| `github_events` | 135.31 | 0.982× | 0.959× | 124.20 | 0.996× | 0.935× |
| `google_maps_api_compact_response` | 65.22 | 1.018× | 0.958× | 68.83 | 1.017× | 0.958× |
| `google_maps_api_response` | 94.07 | 1.010× | 0.840× | 87.46 | 0.990× | 0.812× |
| `gsoc-2018` | 4350.07 | 1.107× | 1.977× | 4689.03 | 1.022× | 1.478× |
| `instruments` | 408.42 | 1.003× | 1.177× | 428.29 | 1.003× | 1.145× |
| `marine_ik` | 13944.33 | 1.014× | 1.318× | 12799.74 | 1.048× | 0.967× |
| `mesh` | 3000.61 | 1.214× | 0.935× | 2775.64 | 1.296× | 0.987× |
| `mesh.pretty` | 4024.70 | 1.193× | 0.956× | 3921.75 | 1.079× | 0.903× |
| `numbers` | 365.85 | 0.961× | 0.998× | 342.91 | 1.002× | 0.989× |
| `random` | 3105.41 | 1.016× | 0.866× | 2866.31 | 1.066× | 0.886× |
| `repeat` | 30.98 | 1.061× | 0.801× | 27.63 | 1.122× | 0.919× |
| `semanticscholar-corpus` | 35043.49 | 1.047× | 1.359× | 31691.43 | 0.991× | 1.366× |
| `tree-pretty` | 85.80 | 1.033× | 0.901× | 82.52 | 0.986× | 0.882× |
| `twitter_api_compact_response` | 25.52 | 1.002× | 1.004× | 23.98 | 1.028× | 1.028× |
| `twitter_api_response` | 32.16 | 1.042× | 0.922× | 32.09 | 1.045× | 0.953× |
| `twitter_timeline` | 118.64 | 1.098× | 0.921× | 121.67 | 1.155× | 0.903× |
| `twitterescaped` | 1640.28 | 1.228× | 1.047× | 1578.32 | 1.166× | 1.086× |
| `update-center` | 2161.74 | 0.973× | 1.102× | 2240.55 | 0.986× | 1.060× |

The byte-input mean vs orjson was 1.022× (7/19) and
the text mean was 0.995× (6/19). For example, the byte-input
ratio was 1.977× on `gsoc-2018` and 0.801× on `repeat`. The large
gains on a few files offset many smaller losses. The 1.008× overall
ratio falls within the observed variation between identical builds.

Against 0.2.0, the biggest gains came on `mesh`, `mesh.pretty` and
`twitterescaped`. The `numbers` byte input regressed by about 4% in
throughput. The table includes both representations of every file.

### Changing inputs

[Five generated batches](benchmarks/rotating.py) each contain 64 distinct
byte documents. The batches exercise short events, shuffled inventory
records, multilingual messages with escapes, mixed numeric arrays and
objects with changing member names. Document seed 69181 is independent
of timing order. Each loop decodes a complete batch. Times are microseconds
per document including iteration and result disposal.

| Workload | GC off µs | vs 0.2.0 | vs orjson | GC on µs | vs 0.2.0 | vs orjson |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| events | 0.616 | 1.110× | 0.845× | 0.595 | 1.036× | 0.860× |
| inventory | 16.455 | 1.001× | 0.846× | 16.079 | 1.004× | 0.868× |
| messages | 17.594 | 1.122× | 0.820× | 18.232 | 1.088× | 0.804× |
| readings | 32.193 | 0.978× | 0.803× | 30.759 | 1.009× | 0.804× |
| maps | 8.590 | 1.162× | 1.108× | 8.309 | 1.103× | 1.075× |

### First use of an input or decoder

`str` can retain its UTF-8 representation. The fresh-text row uses all
5 non-ASCII workloads in the original mixed suite. It prepares a separate
input object for every call before timing and keeps those inputs alive.
The common `next(items)` call is timed. The usual `str` tests reuse one
string, just as the bytes tests reuse one bytes object.

[First decode](benchmarks/first_load.py) measures one `loads(bytes)` call
in each of 31 fresh interpreter processes per decoder and file. The timed
interval excludes interpreter startup, imports, input reads and GC. Median
times in milliseconds on the four orjson files follow.

| File | 0.3.0 ms | orjson ms | json ms | vs orjson |
| --- | ---: | ---: | ---: | ---: |
| canada | 15.796 | 18.642 | 54.228 | 1.180× |
| citm_catalog | 5.823 | 9.878 | 19.418 | 1.696× |
| github | 0.320 | 0.303 | 0.330 | 0.944× |
| twitter | 2.352 | 3.439 | 8.605 | 1.462× |

### Other CPython versions

The following independent runs use the four orjson byte inputs and standard
GIL builds. The CPython 3.12 row here has the same three-process design as
the other versions.

| CPython | 0.2.0 | orjson | json | Control ratio |
| --- | ---: | ---: | ---: | ---: |
| 3.10.22 | 1.007× (2/4) | 1.139× (4/4) | 3.544× (4/4) | 1.017× |
| 3.11.18 | 0.999× (2/4) | 1.160× (4/4) | 4.126× (4/4) | 1.002× |
| 3.12.14 | 1.019× (4/4) | 1.146× (4/4) | 4.136× (4/4) | 0.985× |
| 3.13.18 | 1.036× (3/4) | 1.152× (4/4) | 4.191× (4/4) | 1.041× |
| 3.14.11 | 0.989× (2/4) | 1.116× (4/4) | 4.079× (4/4) | 0.989× |
| 3.15.3 | 1.025× (2/4) | 1.139× (4/4) | 4.344× (4/4) | 0.995× |

## Selecting one field or subtree

`bloodjson.extract(data, path)` validates the whole document in Blood,
then constructs Python objects for the selected value. This is a different
task from returning the full tree. These results are excluded from all
`loads` scores.

The [query benchmark](benchmarks/projection.py) requests the first scalar,
the corresponding scalar at the last array indices, and the first scalar's
parent container. Every call includes parsing and lookup. The lazy
pysimdjson parser is reused and converts selected containers with `as_dict()`
or `as_list()`. The public `extract` call includes packing the path. The
full-decoding alternatives index the resulting Python objects.

Median time per query in microseconds. Across all 12 queries `extract`
achieved 3.095× (12/12) relative to `bloodjson.loads` plus lookup and
0.821× (3/12) relative to lazy pysimdjson.

| Query | extract µs | loads + lookup µs | orjson + lookup µs | Lazy pysimdjson µs |
| --- | ---: | ---: | ---: | ---: |
| canada-first | 2176.27 | 6975.25 | 8227.80 | 3635.79 |
| canada-last | 2269.32 | 6855.00 | 8757.25 | 3576.03 |
| canada-container | 2205.83 | 7099.19 | 8869.05 | 3681.59 |
| citm_catalog-first | 963.87 | 3329.02 | 3991.03 | 749.70 |
| citm_catalog-last | 959.04 | 3237.95 | 4030.18 | 763.25 |
| citm_catalog-container | 988.95 | 3513.61 | 3968.32 | 856.74 |
| twitter-first | 490.23 | 1479.16 | 1738.87 | 284.20 |
| twitter-last | 515.30 | 1517.24 | 1703.79 | 281.88 |
| twitter-container | 509.06 | 1439.87 | 1676.96 | 304.81 |
| github-first | 42.62 | 119.76 | 135.95 | 24.28 |
| github-last | 43.16 | 114.64 | 128.74 | 25.13 |
| github-container | 40.33 | 119.99 | 131.37 | 25.18 |

## Blood without Python

[The native driver](example/measure.blood) parses UTF-8 bytes, observes the
token count and drops the document. It excludes input reads and Python
object creation. Each binary times 13 batches targeting 40 ms. Old
and new binaries ran separately on the same logical CPU, alternating which
ran first over three pairs. These runs are more exposed to changes in
system load than the interleaved Python measurements.

The overall ratio vs 0.2.0 across all 18 workloads was 0.987× (6/18).

| Workload | 0.2.0 µs | 0.3.0 µs | vs 0.2.0 |
| --- | ---: | ---: | ---: |
| scalar | 0.049 | 0.054 | 0.917× |
| small | 0.183 | 0.191 | 0.968× |
| integers | 125.668 | 129.548 | 0.963× |
| decimals | 151.323 | 152.492 | 0.992× |
| exponents | 142.653 | 151.133 | 0.954× |
| literals | 44.660 | 43.203 | 0.991× |
| random_flags | 43.015 | 41.066 | 1.037× |
| short_text | 122.610 | 122.970 | 0.977× |
| long_unicode | 130.670 | 133.469 | 1.008× |
| ascii | 28.503 | 27.977 | 1.022× |
| unicode | 72.775 | 75.276 | 0.964× |
| escaped | 164.937 | 144.957 | 1.102× |
| records | 198.202 | 202.049 | 0.984× |
| pretty | 323.580 | 327.501 | 0.988× |
| unique_keys | 56.887 | 60.110 | 0.920× |
| canada | 2237.041 | 2176.007 | 1.017× |
| citm_catalog | 927.876 | 893.850 | 1.017× |
| twitter | 469.634 | 484.568 | 0.965× |

The range across the three original native pairs was 0.973–1.006×.
The point estimate shows a small slowdown. In particular `unique_keys`,
`scalar` and `exponents` took longer in 0.3.0.

A follow-up used the same executables on the 19 held-out files. It also
ran the 15 generated workloads again, because the driver always includes
them. Each group below uses five pairs with alternating order. These
measurements are separate from the original three pairs.

| Follow-up | vs 0.2.0 | Per-pair range |
| --- | ---: | ---: |
| Held-out files | 1.054× (14/19) | 1.024–1.105× |
| Generated workloads | 0.988× (4/15) | 0.868–1.045× |

Most of the held-out improvement came from `mesh` (1.613×),
`twitterescaped` (1.373×) and `mesh.pretty` (1.223×).
`random` dropped to 0.913×. To see every workload, run
`python benchmarks/report_round3.py --suites native-extra --detail`.

## Separate process check

The original 36-case mixed suite produced per-process means of
1.025×, 1.026× and 1.225× against 0.2.0. In one process the
older binary was unusually slow across several numeric workloads. The
results above retain every sample.

In a [follow-up](benchmarks/isolated.py), each version ran as `bloodjson`
in a fresh interpreter. The unchanged `bench.py` timer measured all 36
cases, with `json` as a control in each process. All five CPU and seed
pairs ran once in each order. The ten pairs are reported separately from
the original run.

The case medians give a **1.041×** ratio against 0.2.0
(30/36 lower medians). The same calculation for
the unchanged standard library gives **1.006×**.
The control column divides the `json` time in the 0.2.0 process by the
`json` time in the 0.3.0 process. Both columns moved substantially
between runs. None of the ten pairs reproduced the 22.5% gain.

| Seed | CPU | First | 0.2.0 / 0.3.0 | json control |
| --- | ---: | ---: | ---: | ---: |
| 8259 | 2 | 0.2.0 | 1.034× | 1.009× |
| 27182 | 3 | 0.3.0 | 1.015× | 0.983× |
| 31415 | 1 | 0.2.0 | 1.020× | 0.992× |
| 1729 | 4 | 0.3.0 | 0.991× | 0.962× |
| 65537 | 0 | 0.2.0 | 1.019× | 0.981× |
| 8259 | 2 | 0.3.0 | 0.901× | 0.892× |
| 27182 | 3 | 0.2.0 | 1.081× | 1.056× |
| 31415 | 1 | 0.3.0 | 1.062× | 1.054× |
| 1729 | 4 | 0.2.0 | 1.040× | 0.990× |
| 65537 | 0 | 0.3.0 | 1.098× | 1.067× |

## Peak process memory

The [memory check](benchmarks/footprint.py) started five fresh CPython
3.12.14 processes per library and file. Each child imported its decoder,
read one file as bytes, collected garbage, disabled cyclic GC and measured
Linux `VmHWM` before and after one full `loads` call with the result
still alive. Each cell shows median **total peak MiB** and, in parentheses,
the median **increase in peak MiB** from the pre-decode high-water mark.
The total includes the interpreter, imports and input. These are approximate
process measurements. Prior peaks, allocator reuse and kernel accounting
can hide small differences.

| Document | 0.2.0 | 0.3.0 | orjson | pysimdjson | RapidJSON | json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| canada | 20.9 (+10.7) | 20.9 (+10.7) | 24.6 (+12.7) | 23.5 (+12.2) | 24.7 (+13.4) | 20.8 (+11.0) |
| citm_catalog | 13.2 (+3.6) | 13.3 (+3.6) | 17.2 (+5.9) | 17.4 (+6.6) | 20.7 (+10.0) | 15.8 (+6.5) |
| twitter | 9.9 (+1.3) | 10.0 (+1.3) | 12.2 (+1.9) | 12.6 (+2.8) | 14.1 (+4.4) | 11.2 (+3.1) |

## What changed

- Blood now validates four hex digits together, emits multi-byte UTF-8
  sequences in one operation and marks strings that stay ASCII after
  unescaping. The Python adapter determines the storage width of short
  Unicode strings while decoding them.
- The integer scanner consumes groups of four digits with a scalar tail.
  Runs of numbers and literals in arrays can continue across JSON whitespace
  after a comma. The same grammar, decimal rounding and fallback paths apply.
- The bounded ASCII member-name cache compares the name length, ends and
  any remaining middle bytes. Adding the ends costs 8 KiB per interpreter
  on x86-64. No object values or input buffers persist between calls.
- Within a document, a fingerprint can now identify shorter repeated
  objects. A match still requires the same depth and a full byte comparison
  with an already validated object. The adapter remembers where mutable
  children occur in a template, then copies each nested list and dictionary
  independently. No fingerprint alone can accept input.
- Flat arrays support direct indexing in Blood. A document flag lets
  `extract` skip an extra scan when every integer fits a signed 64-bit
  word. Otherwise the binding also checks Python's integer limit outside
  the selection.

## Correctness

On the [offline JSONTestSuite](tests/data/README.md), the Blood executable
and CPython extension each accepted **95/95** required valid inputs and
rejected **188/188** required invalid inputs. They accepted 21 of the 35
implementation-defined inputs. Those 35 have no pass or fail score.
The [case-by-case results](benchmarks/results/conformance.json) reproduced
the previous release's decisions exactly.

| Default decoder | Required cases passed |
| --- | ---: |
| bloodjson, Blood and CPython | 283/283 |
| orjson | 283/283 |
| pysimdjson | 283/283 |
| python-rapidjson | 278/283 |
| CPython json | 280/283 |

RapidJSON with `allow_nan=False` also passed 283/283. These checks concern
acceptance and rejection. Passing this corpus does not prove full RFC
compliance. See [format and resource limits](README.md#format-and-resource-limits)
for UTF-8, surrogate, nesting and numeric policies.

The differential run matched CPython's strict UTF-8 and JSON subset on
1,250,000 inputs, including 684,633 rejections. The stress run checked
4,194,304 numbers, 1,048,576 decimal pairs, 147,456 records and 24,576
mutated inputs. The test suite also checks rounding boundaries, Unicode
and mutation independence. Native tests passed AddressSanitizer,
UndefinedBehaviorSanitizer and the Blood guard allocators. The instrumented
Python run included a further 150,000 differential inputs.

As an additional check on record reuse, we decoded each of 361 benchmark
inputs once from bytes and once from text, keeping both results alive.
For each pair we tracked the identity of every list and dictionary,
including objects returned by field lookups on the same input. Among
602,384 containers checked, no mutable object appeared twice within a
result or across live results for that input.

## How the measurements were made

- Linux x86-64 VM, Intel Xeon Platinum 8573C, glibc 2.41. The main run
  used CPython 3.12.14 with `_json`, orjson 3.13.0, pysimdjson 8.0.0
  (simdjson 5.1.1, `icelake` AVX-512) and python-rapidjson 1.26
  (RapidJSON 1.1.0). The results measure their Python bindings.
- Both bloodjson releases used Blood 0.0.24, `BLOOD_CPU=generic`,
  release optimization level 3 and a C adapter built with Clang 21.1.5
  at `-O3`. The runner imports the previous wheel, current installation
  and control as separate modules and records the extension SHA-256 hashes.
- The familiar inputs were available for optimization. The implementation
  was frozen before fetching and timing the other 19 files. The SHA-256
  of the implementation file manifest was
  `23d012e8f59256c7d69b1ecdff65ba39fa4a74cdebcba1b3692be4bc1cfdad9d`.
  The same file hashes were checked again after timing. The original
  [timer](benchmarks/bench.py), input generator and previous results are
  unchanged from 0.2.0.
- Before timing a Python workload, the driver checked each decoder against
  the standard library's `json` for exact types, dictionary order and
  `float.hex()` results, including negative zero. Every Python decoder
  matched on all its timed inputs. Input preparation and correctness
  checks stayed outside the timer. Each timed call included result
  construction and release.
- The [runner](benchmarks/run_round3.py) starts one process per suite
  and seed, pins it to one logical CPU, calibrates loops per decoder,
  and shuffles decoder order for each repetition. Cyclic GC is disabled
  during timing except for the explicitly enabled changing-input run.
  The same input sequence is used for all decoders.
- The three principal suites used order and Python hash seeds 8259, 27182,
  31415, 1729 and 65537 on CPUs 2, 3, 1, 4 and 0 respectively. The two
  familiar file suites used 25 repetitions targeting 35 ms per sample.
  The held-out suite used 19 repetitions targeting 25 ms. Other warm
  in-process suites used the first three seeds, 19 repetitions and the
  25 ms target. The first-use, separate-process and native runs are
  described above.
- No fastest-run selection or removal of outliers. All 94 JSON reports are in
  [the archives](benchmarks/results/round3/). Repeated inputs can favor
  caches, varying document types can favor different parsers, and all
  measurements include noise from shared hardware. Test your own workload.

## Reproduce the results

Inspect the stored results using only the Python standard library.

```sh
python benchmarks/report_round3.py
python benchmarks/report_round3.py --suites holdout rotating gc --detail
python benchmarks/report_round3.py --unpack build/recorded-runs
python benchmarks/footprint.py --read build/recorded-runs/footprint.json
python benchmarks/isolated.py --read build/recorded-runs
```

To run the comparisons again, use a clean checkout of this revision,
the build tools in [README.md](README.md) and an activated CPython 3.12
environment. Use a new output directory for each run. Adjust CPU IDs for
your allocation or omit `--cpus` and `--cpu` to skip affinity pinning.

```sh
export BLOOD_CPU=generic CC=clang
git ls-files -- core bridge example python pyproject.toml setup.py workspace.blood | xargs sha256sum | sha256sum
mkdir -p build/previous-src build/previous-wheels
git archive c63d06c25f48 | tar -x -C build/previous-src
python -m pip wheel --no-deps --wheel-dir build/previous-wheels ./build/previous-src
python -m pip install . -r benchmarks/requirements.txt
python benchmarks/fetch_data.py
python benchmarks/fetch_data.py --orjson
python benchmarks/fetch_holdout.py
python benchmarks/run_round3.py --previous build/previous-wheels/bloodjson-0.2.0-*.whl \
    --cpus 2 3 1 4 0 --output build/results
python benchmarks/report_round3.py --data build/results
python benchmarks/footprint.py --previous build/previous-wheels/bloodjson-0.2.0-*.whl \
    --cpu 2 --output build/results/footprint.json

blood build example.main --release --opt 3 -o build/example
python benchmarks/conformance.py --native build/example --variants
python tools/differential.py --rounds 250000 --seed 8259
python tools/stress.py --batches 8192 --seed 31415
bash tools/sanitize.sh 30000
```

For each additional interpreter, build both versions in its own environment
and wheel directory, install the matching orjson, and run
`run_round3.py` with `--suites versions --cpus 2 3 1`. Use an output
directory such as `build/results/cp311`. Rerun the report on `build/results`.

To reproduce the standalone Blood comparison, run the following from
the source root on Linux after fetching the three nativejson fixtures.

```sh
mkdir -p build/results/native
(cd build/previous-src && blood build example.measure.main --release --opt 3 -o ../old)
blood build example.measure.main --release --opt 3 -o build/new
for pair in 8259:2 27182:3 31415:1; do
    seed=$(echo "$pair" | cut -d: -f1)
    cpu=$(echo "$pair" | cut -d: -f2)
    order="old new"
    if [ "$cpu" = 3 ]; then order="new old"; fi
    for name in $order; do
        python benchmarks/native.py --data build/fixtures --binary "build/$name" \
            --cpu "$cpu" --output "build/results/native/$name-$seed.json"
    done
done
python benchmarks/report_round3.py --data build/results --suites native --detail
```

The supplementary native measurements used the same binaries and
`--data build/holdout`. The first pair started with the new build.

```sh
mkdir -p build/results/native-extra
for pair in 8259:2 27182:3 31415:1 1729:4 65537:0; do
    seed=$(echo "$pair" | cut -d: -f1)
    cpu=$(echo "$pair" | cut -d: -f2)
    order="new old"
    if [ "$cpu" = 3 ] || [ "$cpu" = 4 ]; then order="old new"; fi
    for name in $order; do
        python benchmarks/native.py --data build/holdout --binary "build/$name" \
            --cpu "$cpu" --output "build/results/native-extra/$name-$seed.json"
    done
done
python benchmarks/report_round3.py --data build/results --suites native-extra --detail
```

To repeat the separate-process follow-up, use the CPython 3.12 environment
and the same 0.2.0 wheel as in the original comparison.

```sh
python benchmarks/isolated.py --previous build/previous-wheels/bloodjson-0.2.0-*.whl \
    --cpus 2 3 1 4 0 --output build/results
```
