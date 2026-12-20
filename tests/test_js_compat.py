"""Cross-language checks against devalue itself (JavaScript, run with Node).

The tests need Node and ``npm install`` in tests/js. Without them they are
skipped, unless PYDEVALUE_REQUIRE_JS=1 is set (as in CI).
"""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

import pydevalue as d

JS_DIR = Path(__file__).parent / "js"
NODE = shutil.which("node")
HAVE_JS = NODE is not None and (JS_DIR / "node_modules" / "devalue").is_dir()
CASES = int(os.environ.get("PYDEVALUE_RANDOM_CASES", "400"))

if not HAVE_JS:
    if os.environ.get("PYDEVALUE_REQUIRE_JS") == "1":
        raise RuntimeError("Node and tests/js/node_modules are required (PYDEVALUE_REQUIRE_JS=1)")
    pytestmark = pytest.mark.skip(reason="node or devalue not installed in tests/js")


class Vector:
    def __init__(self, x: Any, y: Any) -> None:
        self.x = x
        self.y = y


REDUCERS = {"Vector": lambda v: isinstance(v, Vector) and [v.x, v.y]}
REVIVERS = {"Vector": lambda xy: Vector(xy[0], xy[1])}


def run_js(*args: str, stdin: str | None = None) -> Any:
    assert NODE is not None
    proc = subprocess.run(
        [NODE, str(JS_DIR / "compat.mjs"), *args],
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        cwd=JS_DIR,
    )
    return json.loads(proc.stdout)


def rewrite(text: str) -> str | None:
    try:
        return d.stringify(d.parse(text, REVIVERS), REDUCERS)
    except ValueError:
        return None


@pytest.fixture(scope="module")
def fixtures() -> list[dict[str, Any]]:
    return run_js("fixtures", str(CASES))  # type: ignore[no-any-return]


def test_python_rewrites_javascript_output_byte_for_byte(fixtures: list[dict[str, Any]]) -> None:
    expected = run_js("roundtrip", stdin=json.dumps([f["text"] for f in fixtures]))
    failures = []
    for case, want in zip(fixtures, expected, strict=True):
        got = rewrite(case["text"])
        if got != want:
            failures.append((case["name"], case["text"], want, got))
    assert not failures, failures[:3]


def test_handpicked_values_read_as_expected(fixtures: list[dict[str, Any]]) -> None:
    by_name = {f["name"]: f["text"] for f in fixtures}
    assert d.parse(by_name["date"]) == datetime(2026, 12, 20, 6, 30, 15, 123000, tzinfo=timezone.utc)
    assert d.parse(by_name["invalid-date"]) == d.JSDate("")
    assert d.parse(by_name["bigints"]) == [1, -123456789012345678901234567890]
    cyclic = d.parse(by_name["cycle"])
    assert cyclic["self"] is cyclic
    shared = d.parse(by_name["shared"])
    assert shared[0] is shared[2] is shared[1]["y"]
    assert d.parse(by_name["holes"]) == [1, d.HOLE, 3, d.HOLE]
    sparse = d.parse(by_name["sparse"])
    assert isinstance(sparse, d.SparseArray) and sparse.length == 1000001 and sparse[1000000] == "far"
    typed = d.parse(by_name["typed"])
    assert typed[0].buffer is typed[1].buffer is typed[2].buffer
    assert typed[0].byte_offset == 2 and typed[0].length == 4
    vectors = d.parse(by_name["vector"], REVIVERS)
    assert isinstance(vectors[0], Vector) and (vectors[0].x, vectors[0].y) == (1, 2)
    assert d.parse(by_name["undefined-root"]) is d.UNDEFINED
    assert math.copysign(1, d.parse(by_name["negative-zero-root"])) == -1


KEYS = ["a", "b", "x.y", "0", "7", "10", "01", "é", "", "$id", "<"]
STRINGS = ["", "hello", "<script>", "ü", "😀", "line\nbreak", '"q"', "\u2028\u2029", "\\"]


def python_value(rnd: random.Random, depth: int, pool: list[Any]) -> Any:
    r = rnd.random()
    if pool and r < 0.08:
        return rnd.choice(pool)
    if depth <= 0 or r < 0.45:
        kind = rnd.randrange(15)
        if kind == 0:
            return rnd.randrange(-1000, 1000)
        if kind == 1:
            return (rnd.random() - 0.5) * 10 ** rnd.randrange(-20, 20)
        if kind == 2:
            return rnd.choice([math.nan, math.inf, -math.inf, -0.0, 0.0, 2**53 - 1, 1e21, 5e-324])
        if kind == 3:
            return rnd.choice(STRINGS)
        if kind == 4:
            return d.UNDEFINED
        if kind == 5:
            return None
        if kind == 6:
            return rnd.random() < 0.5
        if kind == 7:
            return rnd.choice([d.BigInt(rnd.randrange(10**6)), 2**64 + rnd.randrange(100), -(2**70)])
        if kind == 8:
            return datetime(1000, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=rnd.randrange(2 * 10**14))
        if kind == 9:
            return rnd.choice([d.JSRegExp("a.b", "g"), d.JSRegExp("x\\/y", "i"), d.JSRegExp("(?:)")])
        if kind == 10:
            return rnd.choice([d.URL("https://example.com/a%20b?x=1#f"), d.URLSearchParams("a=1&b=2")])
        if kind == 11:
            buffer = d.ArrayBuffer(bytes(range(16)))
            return rnd.choice(
                [
                    d.TypedArray.of("Float64Array", [0.1, math.nan]),
                    d.TypedArray("Uint8Array", buffer, 4, 4),
                    d.TypedArray("DataView", buffer),
                    bytes([1, 2, 3]),
                    buffer,
                ]
            )
        if kind == 12:
            return d.Boxed(rnd.choice([5, "s", True, d.BigInt(7), math.nan]))
        if kind == 13:
            return Vector(rnd.randrange(10), rnd.choice(STRINGS))
        return rnd.choice(KEYS)
    kind = rnd.randrange(7)
    value: Any
    if kind == 0:
        value = []
        pool.append(value)
        for _ in range(rnd.randrange(5)):
            value.append(python_value(rnd, depth - 1, pool) if rnd.random() < 0.8 else d.HOLE)
    elif kind == 1:
        value = d.SparseArray(rnd.randrange(1, 60))
        pool.append(value)
        value.items[rnd.randrange(value.length)] = python_value(rnd, depth - 1, pool)
    elif kind in (2, 3):
        value = d.NullObject() if rnd.random() < 0.15 else {}
        pool.append(value)
        for _ in range(rnd.randrange(4)):
            value[rnd.choice(KEYS)] = python_value(rnd, depth - 1, pool)
    elif kind == 4:
        value = d.JSSet()
        pool.append(value)
        for _ in range(rnd.randrange(4)):
            value.add(python_value(rnd, depth - 1, pool))
    elif kind == 5:
        value = d.JSMap()
        pool.append(value)
        for _ in range(rnd.randrange(3)):
            value[python_value(rnd, depth - 1, pool)] = python_value(rnd, depth - 1, pool)
    else:
        value = Vector(python_value(rnd, depth - 1, pool), python_value(rnd, depth - 1, pool))
    return value


def test_javascript_reads_python_output() -> None:
    texts = [d.stringify(python_value(random.Random(i), 4, []), REDUCERS) for i in range(CASES)]
    js = run_js("roundtrip", stdin=json.dumps(texts))
    failures = []
    unchanged = 0
    for text, out in zip(texts, js, strict=True):
        ours = rewrite(text)
        if out is None or out != ours:
            failures.append((text, out, ours))
        unchanged += out == text
    assert not failures, failures[:3]
    assert unchanged >= len(texts) * 0.95
