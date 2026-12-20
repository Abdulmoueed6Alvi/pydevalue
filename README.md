# pydevalue

Read and write [devalue](https://github.com/sveltejs/devalue) payloads in
Python.

devalue (about 34 million npm downloads a week) is the serializer SvelteKit
uses for page data (`__data.json`), form actions and server-rendered pages.
It keeps what JSON loses: dates, `Map`, `Set`, `bigint`, `undefined`, `NaN`,
typed arrays, and repeated or circular references. Its output looks like
this:

```json
[{"post":1},{"id":2,"title":3,"published":4,"tags":5},["BigInt","1"],"Hi",
 ["Date","2026-12-02T10:00:00.000Z"],["Set",6,7],"svelte","python"]
```

`pydevalue` reads that into Python values and writes it from them, and its
output is **the same text devalue writes**. Use it to read a SvelteKit app's
data from Python, or to serve data to a SvelteKit front end from a Python
backend.

```sh
pip install pydevalue
```

No dependencies. Python 3.10+. Fully typed.

## Quick start

```python
from datetime import datetime, timezone
import pydevalue

text = pydevalue.stringify({
    "when": datetime(2026, 1, 2, tzinfo=timezone.utc),
    "tags": pydevalue.JSSet(["a", "b"]),
    "views": 2**70,
})
# [{"when":1,"tags":2,"views":5},["Date","2026-01-02T00:00:00.000Z"],["Set",3,4],"a","b",
#  ["BigInt","1180591620717411303424"]]

value = pydevalue.parse(text)
value["when"].year      # 2026
value["views"] + 1      # 1180591620717411303425
```

`unflatten` takes JSON that is already parsed, which is what you get from a
SvelteKit `__data.json` response:

```python
import json, urllib.request
import pydevalue

body = json.load(urllib.request.urlopen("https://example.com/blog/hello/__data.json"))
for node in body["nodes"]:
    if node.get("type") == "data":
        data = pydevalue.unflatten(node["data"])
```

`examples/sveltekit_data.py` runs this on a saved response.

## Types

| JavaScript                  | Python, writing                                  | Python, reading          |
|-----------------------------|--------------------------------------------------|--------------------------|
| `Date`                      | `datetime` (naive = UTC), `date`                 | `datetime` in UTC        |
| invalid or out-of-range Date| `JSDate("")`                                     | `JSDate` (the ISO text)  |
| `bigint`                    | `BigInt`, or any `int` beyond ±(2⁵³−1)           | `BigInt` (an `int`)      |
| `undefined`                 | `pydevalue.UNDEFINED`                            | `UNDEFINED`              |
| `NaN`, `±Infinity`, `-0`    | `float`                                          | `float`                  |
| `Map`                       | `JSMap`, or a `dict` with non-string keys        | `JSMap`                  |
| `Set`                       | `JSSet`, `set`, `frozenset`                      | `JSSet`                  |
| array holes                 | `HOLE` in a list                                 | `HOLE`                   |
| very sparse array           | `SparseArray(length, {index: value})`            | `SparseArray`            |
| `RegExp`                    | `JSRegExp`, compiled `re.Pattern`                | `JSRegExp`               |
| `URL`, `URLSearchParams`    | `URL`, `URLSearchParams` (both `str`)            | the same                 |
| boxed `Object(5)`           | `Boxed(5)`                                       | `Boxed`                  |
| `Object.create(null)`       | `NullObject` (a `dict`)                          | `NullObject`             |
| typed arrays, `DataView`    | `TypedArray`, `bytes`, `array.array`             | `TypedArray`             |
| `ArrayBuffer`               | `ArrayBuffer`                                    | `ArrayBuffer`            |
| `Temporal.*`                | `Temporal(kind, text)`                           | `Temporal`               |
| plain object / array        | `dict` with string keys, `list`, `tuple`, dataclass | `dict`, `list`        |

Typed arrays keep their buffer: two views of one `ArrayBuffer` still share
it after a round trip. `TypedArray.of("Float32Array", [1.5])` makes one,
`tolist()` reads the numbers and `tobytes()` the bytes.

`JSMap` and `JSSet` keep insertion order and follow JavaScript's rules: keys
can be dicts or lists, and only strings, numbers, booleans, `None` and bigints
match by value; everything else matches by identity.

Repeated values are written once and point to the same object when read
back, and cycles work. Like devalue, the same string or number appearing
twice is written once too.

## Custom types

Reducers and revivers work as in devalue: a reducer returns something truthy
for values of its type (written as `[name, that]`) and something falsy for
everything else; the reviver rebuilds the value from it.

```python
from dataclasses import dataclass

@dataclass
class Vector:
    x: float
    y: float

text = pydevalue.stringify(Vector(1, 2), {"Vector": lambda v: isinstance(v, Vector) and [v.x, v.y]})
# [["Vector",1],[2,3],1,2]
pydevalue.parse(text, {"Vector": lambda xy: Vector(*xy)})   # Vector(x=1, y=2)
```

Unregistered dataclasses are written as plain objects. Other objects raise
`DevalueError`, whose `path` says where the value was (`.users[0].avatar`).

## Safety

- Output is safe to put inside a `<script>` tag: `<`, U+2028 and U+2029 are
  escaped, as devalue does.
- `parse` refuses `__proto__` keys and invalid structure ("Invalid input"),
  and a sparse array's declared length never allocates memory: a payload
  claiming four billion slots costs nothing.

## Compatibility

- Format: devalue 6 (`stringify` / `parse` / `unflatten`). `uneval`, which
  writes JavaScript source, is not included.
- Tested against devalue 6.0.4 on Node 22: thousands of random values with
  holes, sparse arrays, typed array views, boxed values, null-prototype
  objects, odd keys and shared references are written by JavaScript and
  re-written by Python byte for byte, and the other way round.
- Dates have millisecond precision.

## Development

```sh
pip install -e ".[dev]"
(cd tests/js && npm install)       # devalue, for the cross-language tests
pytest
ruff check . && ruff format --check . && mypy
```

Without Node the cross-language tests are skipped; `PYDEVALUE_REQUIRE_JS=1`
makes them required (CI sets it).

## License

MIT. pydevalue is a port of devalue by Rich Harris and contributors (MIT).
It is not affiliated with the devalue or Svelte projects.
