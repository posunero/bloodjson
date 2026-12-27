# bloodjson 0.1.0, simdjson, orjson and RapidJSON

The [0.2.0 optimization report](OPTIMIZATION.md) reruns the full-document
comparison after changes to number parsing, record reuse and Unicode handling.

For full Python objects, **bloodjson was faster than `simdjson.loads` on
31 of 36 cases and `rapidjson.loads` on all 36**. **orjson was faster than
bloodjson in 24 cases**, including all six comparisons on public documents.
For reading one scalar field from those documents, a reused simdjson parser
with lazy access was the fastest option.

These results cover bloodjson 0.1.0 on CPython 3.12.14, Linux x86-64. This
comparison ran separately from the [broader benchmark](BENCHMARKS.md). All
decoders returned the same values, Python types, key order and binary64
numbers on the timing inputs.

## Full Python objects

Each of 18 documents was decoded from both UTF-8 bytes and an existing
Python `str`. Every call constructed a complete Python value and released it.
The two reuse rows retain the decoder between calls. In particular, simdjson
still built a full Python tree with `parse(data, True)`.

Ratios divide the other decoder's median time by bloodjson's median time.
**Above 1× favors bloodjson.** Each case counts equally. The bytes, text and
overall columns give geometric means. The median column gives the middle of the
36 individual ratios. The last column counts lower bloodjson medians,
including small differences that can change across runs.

| Decoder | Bytes | Reused text | Overall geometric mean | Median ratio | bloodjson faster |
| --- | ---: | ---: | ---: | ---: | ---: |
| `json.loads` | 3.00× | 3.01× | 3.01× | 2.70× | 36/36 |
| `simdjson.loads` | 1.48× | 1.68× | 1.58× | 1.34× | 31/36 |
| Reused `simdjson.Parser` | 1.39× | 1.57× | 1.48× | 1.32× | 30/36 |
| `orjson.loads` | 0.98× | 1.08× | 1.03× | 0.85× | 12/36 |
| `rapidjson.loads` | 2.55× | 2.62× | 2.59× | 2.34× | 36/36 |
| Reused `rapidjson.Decoder` | 2.62× | 2.68× | 2.65× | 2.43× | 36/36 |

**Why the orjson numbers differ.** Large gains on arrays of booleans and
nulls, long ASCII strings, and a reused Unicode string lifted bloodjson's
geometric mean. The median case favored orjson. Seven of the 36 pairs were
within 5% of each other. On the three public files alone, orjson averaged
**1.24× the speed of bloodjson** across bytes and reused text.

### Public files

Median milliseconds per decode. Lower is faster.

| Document | Input | bloodjson | simdjson | Reused simdjson | orjson | RapidJSON | Python json |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Canada | bytes | 11.390 | 10.696 | 10.387 | 9.210 | 50.084 | 46.006 |
| CITM | bytes | 5.160 | 5.445 | 5.314 | 4.008 | 10.733 | 14.276 |
| Twitter | bytes | 2.192 | 3.661 | 3.467 | 1.782 | 6.251 | 6.771 |
| Canada | str | 12.075 | 11.416 | 11.842 | 9.690 | 55.301 | 49.124 |
| CITM | str | 5.683 | 5.692 | 5.490 | 4.205 | 8.437 | 14.064 |
| Twitter | str | 2.032 | 3.508 | 3.533 | 1.855 | 4.775 | 6.223 |

The three public files are GeoJSON coordinates (Canada), an event catalog
(CITM) and multilingual tweets (Twitter). The remaining 15 inputs range
from a five-byte scalar to 10,000-element numeric and literal arrays.
See [inputs](benchmarks/cases.py) and [all timing samples](benchmarks/results/comparison/full.json).

### Fresh Unicode strings

CPython can cache the UTF-8 representation of a reused string. In a second
run, each decoder received a distinct, freshly prepared `str` for every call
on the five workloads containing non-ASCII bytes. The preparation cost was
outside the timer. Bloodjson beat `simdjson.loads` on four, `orjson.loads`
on two, and `rapidjson.loads` on all five. The [fresh text samples](benchmarks/results/comparison/fresh.json)
are separate from the 36-case comparison.

## One field from a large document

This test returns just the first longitude, first event ID or first tweet ID
from a UTF-8 byte buffer. Each timed call parses the input, follows the same
key and index path and returns the same Python scalar. The lazy column uses
`simdjson.Parser.parse(data)` with a reused parser. Its proxies let the
caller skip constructing unused Python objects. The other columns call
`loads` before following the path.

Median milliseconds per parse and lookup. Lower is faster.

| Document | bloodjson | simdjson lazy | simdjson full | orjson | RapidJSON | Python json |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Canada | 11.057 | 3.936 | 10.870 | 9.616 | 48.699 | 46.029 |
| CITM | 3.884 | 0.813 | 5.504 | 4.036 | 11.002 | 14.512 |
| Twitter | 2.286 | 0.292 | 3.529 | 1.747 | 6.460 | 6.356 |

For these three lookups, lazy simdjson was **2.8× to 7.8× faster** than
bloodjson. See the [lookup paths](benchmarks/one_field.py) and
[per-sample results](benchmarks/results/comparison/one_field.json).

## Conformance

On [JSONTestSuite](tests/data/README.md), bloodjson, orjson and pysimdjson
each accepted all 95 required valid documents and rejected all 188 required
invalid documents. The 35 implementation-defined cases are unscored.
RapidJSON passed 278/283 by default and **283/283 with `allow_nan=False`**.
Its default parser accepted `-NaN`, `Inf`, `NaN`, `Infinity` and `-Infinity`.
Timings use the default settings. Reusing either decoder preserved its test
results. See [per-file outcomes](benchmarks/results/conformance.json) and
[bloodjson's format limits](README.md#format-and-resource-limits).

## Reproduce

The run used pysimdjson 8.0.0 (simdjson 5.1.1, `icelake` AVX-512 backend),
orjson 3.13.0, python-rapidjson 1.26 (RapidJSON 1.1.0), and the standard
library with `_json` enabled. Bloodjson used its portable `BLOOD_CPU=generic`
build. The benchmark process was pinned to logical CPU 2 of an Intel Xeon
Platinum 8573C virtual machine. The driver warmed each decoder, calibrated
batches to about 35 ms and shuffled decoder order for 15 samples.
`timeit` disabled cyclic garbage collection within each batch. The script
checks outputs before timing and records loop counts and fixture hashes.

After [installing from source](README.md#python), run the following from
the repository root. Adjust `--cpu 2` to your available CPUs or omit it.

```sh
python -m pip install -r benchmarks/requirements.txt
python benchmarks/fetch_data.py build/fixtures
export PYTHONHASHSEED=8259
decoders="bloodjson json simdjson orjson rapidjson"
python benchmarks/bench.py --parsers $decoders --reuse --data build/fixtures \
  --repeat 15 --ms 35 --cpu 2 --output build/full.json
python benchmarks/bench.py --parsers $decoders --reuse --data build/fixtures \
  --repeat 15 --ms 35 --cpu 2 --input fresh-str --output build/fresh.json
python benchmarks/one_field.py --data build/fixtures --cpu 2 --output build/one_field.json
python benchmarks/conformance.py --variants --output build/conformance.json
python benchmarks/summarize.py build/full.json
python benchmarks/summarize.py build/full.json --cases canada citm_catalog twitter
```

To inspect the saved results without installing any external packages,
run `python benchmarks/summarize.py benchmarks/results/comparison/full.json`.
