# bloodjson

Parse one [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) JSON document in
[Blood](https://blood-lang.org) or CPython. The [Blood library](core/) handles
the grammar, UTF-8, escapes, numbers and navigation. A small [Blood bridge](bridge/python.blood)
passes the finished document to a [C extension](python/native.c) that builds
ordinary Python objects. Both interfaces use the same parser.

Version **0.4.0** speeds up runs of similar objects, integer arrays, numeric
matrices and escaped strings. The Blood and CPython decoders both pass
all 283 required JSONTestSuite cases.

See the [90-file comparison](benchmarks/round4/) for the preliminary timing
results, per-file losses, raw samples and controls. Earlier results cover
[0.3.0 and field extraction](PERFORMANCE.md), [0.2.0](OPTIMIZATION.md)
and the [first release](COMPARISON.md).

## Python

The extension has been tested on **CPython 3.10–3.15**, standard GIL builds,
on Linux x86-64. Install the [Blood compiler](https://github.com/anomalyco/blood#get-started)
and make `blood` and Clang available on `PATH`. The workspace pins Blood
**0.0.24**, an early pre-alpha compiler. The Python build also needs the
CPython development headers and a C11 compiler. The following commands
were verified with Clang 21.

```sh
git clone https://github.com/posunero/bloodjson.git
cd bloodjson
python -m venv .venv
. .venv/bin/activate
blood --version
python -m pip install .
```

The installed extension includes the Blood runtime and has no third-party
runtime dependencies. It uses `BLOOD_CPU=generic` by default. For a local
CPU-specific build, use `BLOOD_CPU=native python -m pip install .`. Set
`BLOOD` to the compiler path if it is outside `PATH`.

If you already have a wheel bundle for Linux x86-64 with glibc 2.34+, install
from its extracted directory using
`python -m pip install --no-index --find-links ./wheels bloodjson==0.4.0`.

### Decode a document

```python
import bloodjson

doc = bloodjson.loads(b'{"name":"Ada","scores":[5,8,13],"active":true}')
assert sum(doc["scores"]) == 26
assert bloodjson.loads(r'"\uD83D\uDE80"') == "🚀"

try:
    bloodjson.loads('{"items":[1,]}')
except bloodjson.JSONDecodeError as error:
    print(error.msg, error.lineno, error.colno)
```

- `loads(data, /)` accepts a `str`, UTF-8 `bytes`, `bytearray` or buffer such as
  `memoryview`. Mutable and other buffer inputs are copied before parsing.
- `load(fp)` reads a text or binary file to EOF. For example, inside
  `with open("data.json", "rb") as f:` use `data = bloodjson.load(f)`.
- Results use `dict`, `list`, `str`, `int`, `float`, `bool` and `None`. Later
  duplicate names replace earlier values without changing insertion order.
- The extension can reuse up to 1,024 unescaped ASCII object names of at
  most 64 bytes each across calls. Use `bloodjson.clear_key_cache()` to
  drop those references, for example after processing sensitive field names.
  Previously returned objects remain valid. The cache holds no input
  buffers, member values or containers.
- `JSONDecodeError` is the standard `json.JSONDecodeError`. Its `pos` is a
  zero-based character index. `lineno` and `colno` are one-based. Invalid binary
  UTF-8 raises `UnicodeDecodeError`. A Python string containing a raw surrogate
  raises `UnicodeEncodeError`.
- This is a whole-document decoder. It has no encoder, streaming interface,
  custom hooks or optional `json.loads` keyword arguments. It holds the GIL.

### Extract one field or subtree

```python
import bloodjson

data = b'{"results":[{"name":"Ada","scores":[5,8,13]}],"page":1}'
assert bloodjson.extract(data, ("results", 0, "name")) == "Ada"
assert bloodjson.extract(data, ["results", 0, "scores"]) == [5, 8, 13]
assert bloodjson.extract(data, ()) == bloodjson.loads(data)
```

`extract(data, path, /)` accepts the same document inputs as `loads`. Give it
a tuple or list of exact `str` keys and nonnegative `int` indices. String keys
are literal, so dots, slashes and numeric-looking names have no special
meaning. A duplicate name selects its last value. An empty path selects
the entire document.

The parser checks the whole input and keeps its token array. Only the
selected result needs a Python object tree. Python's integer digit limit
still applies to skipped integers. A malformed document raises the same
decoding errors even when the bad data follows the requested field.
A valid document with no matching path raises `LookupError`. Negative
indices raise `ValueError` and invalid path types, including boolean
components, raise `TypeError`.

For several lookups in one document, call `loads` once and index the
result. Every call to `extract` parses its input again.

## Blood

Only the `core` package is needed for a Blood application. Copy it into your
workspace, list that folder in `workspace.blood` and add
`Dep { name: "bloodjson" }` to the application's `deps` in `package.blood`.
The [example](example/) shows the dependency and error handling. The parser
package has no FFI or host capabilities.

```blood
namespace app

pub fn total() -> i64 fails { bloodjson.Error } {
    let doc = bloodjson.parse_text(r#"{"scores":[5,8,13]}"#)?
    let .Some(scores) = doc.root().get("scores") else { return 0 }
    let items = scores.children()
    let sum: i64 = 0
    while items.next() is .Some(item) {
        sum += item.as_i64() ?? 0
    }
    sum
}
```

Run the example from the source root. It reads one document from standard
input and prints the root kind and, for a container, the member count.

```sh
mkdir -p build
blood build example.main --release -o build/example
printf '%s\n' '{"scores":[5,8,13]}' | build/example
# Kind.Object (1)
```

`parse(input: [u8])` validates UTF-8. Use `parse_text(text: str)` to reuse
Blood's UTF-8 guarantee. Both return a `Document` that borrows the input or
fail with a `bloodjson.Error`. Its `at` is a **zero-based byte offset**, with
`reason` and `message()` describing the error. The binding-only helper
`parse_prevalidated_utf8` requires bytes already known to be valid UTF-8.

| Operation on a `Value` | Result |
| --- | --- |
| `kind()` | `Null`, `Bool`, `Integer`, `Float`, `String`, `Array` or `Object` |
| `len()` | Optional count of array elements or object pairs, including duplicates |
| `get(key)` | Last matching value of an object member, as an option |
| `at(index)` | Optional zero-based array element |
| `children()` | A cursor whose `next()` yields array values or alternating keys and values in source order |
| `as_bool()`, `as_i64()`, `as_u64()` | Optional scalar of the requested type and range |
| `big_integer()` | Borrowed decimal spelling of an integer outside the signed 64-bit range |
| `as_f64()` | Optional binary64 value of any numeric node, possibly rounded |
| `string_bytes()`, `as_str()` | Borrowed decoded bytes or owned valid UTF-8 text, respectively |

Keep the input and document alive for the lifetime of their views.
`at` indexes a flat array directly when every child occupies one token.
Otherwise `at` and `get` scan siblings and skip entire subtrees in one
step. Prefer `children()` when visiting all elements. The document's
`has_wide_integers()` flag reports integers outside the signed 64-bit range.
`token_index()` gives the position of a value in `Document.tokens()` after
following any reference to a previously validated object.

## Format and resource limits

- Input must contain one JSON value, with optional spaces, tabs, CR or LF.
  The parser rejects a leading BOM, UTF-16/32 bytes, comments, trailing commas,
  leading zeros, raw control characters and the tokens `NaN`, `Infinity` and
  `-Infinity`.
- The parser combines UTF-16 surrogate escape pairs. As allowed by the JSON
  grammar and discussed in [section 8.2](https://www.rfc-editor.org/rfc/rfc8259#section-8.2),
  an isolated escaped surrogate survives in Python. In Blood its bytes are
  WTF-8 and `as_str()` returns `None`. Raw UTF-8 encodings of surrogates fail.
- Integers stay exact. Python enforces its configured integer digit limit and
  raises `ValueError` when exceeded. Fractions and exponent forms use binary64.
  As in CPython, a valid number such as `1e999` can overflow to infinity and
  a tiny negative number can underflow to negative zero.
- At most **1,024** nested containers and **4,294,967,295** UTF-8 input bytes
  are allowed. The parser and Python builder use explicit stacks for deep
  documents. The native document uses 16 bytes per token plus allocation
  slack and decoded escapes. Python objects need additional space. Bound
  input size to your memory budget when processing untrusted documents.
- Within one call, byte-identical objects at the same depth may reuse a
  validated subtree. Blood values still expose every member in order.
  Python makes independent copies of all lists and dictionaries, including
  nested ones. Only shallow records qualify for copying, with recursion
  bounded to 16 levels. No record or document cache survives the call.
- For similar sibling objects the parser checks every key and separator
  before reusing its layout. The Python builder can share equal immutable
  fields within the document. On GIL-enabled release builds of CPython
  3.11–3.15 with the matching internal dictionary header, it can fill a
  private copy of a dictionary directly. Other builds use ordinary item
  insertion. Set `CFLAGS=-DBLOODJSON_PORTABLE_DICT` when compiling to
  force the fallback.

## Verification

Run these commands at the source root after installing the extension.

```sh
blood check
blood lint
blood test --release
python -X dev -m unittest discover -s tests
python -m unittest discover -s benchmarks
python tools/differential.py --rounds 250000 --seed 8259
python tools/stress.py --batches 8192 --seed 31415
python benchmarks/report_round3.py
```

The Python tests include an [offline JSONTestSuite snapshot](tests/data/README.md),
all Unicode scalars and isolated UTF-16 escape units, and independently constructed
binary64 rounding boundaries. The stress test checks the scaling table,
decimal pairs, repeated records and mutations of each input family. On Linux
with Clang's sanitizer runtime installed, `bash tools/sanitize.sh 30000`
runs the Python tests and additional differential checks with instrumented
native code. See [PERFORMANCE.md](PERFORMANCE.md) for the benchmark commands.

## License

The project uses the [MIT license](LICENSE).
[Blood runtime notices](licenses/blood/) accompany the binary distribution.
The [JSONTestSuite license](tests/data/LICENSE-JSONTestSuite.txt) applies to
the corpus included with the source.
