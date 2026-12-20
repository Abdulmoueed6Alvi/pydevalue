from __future__ import annotations

import array
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone

import pytest

import pydevalue as d

UTC = timezone.utc


def roundtrip(value):
    return d.parse(d.stringify(value))


def test_plain_values():
    assert d.stringify({"a": 1, "b": [True, None, "x"]}) == '[{"a":1,"b":2},1,[3,4,5],true,null,"x"]'
    assert d.parse('[{"a":1,"b":2},1,[3,4,5],true,null,"x"]') == {"a": 1, "b": [True, None, "x"]}


def test_repeated_primitives_share_a_slot():
    assert d.stringify(["x", "x", 1, 1.0]) == '[[1,1,2,2],"x",1]'


def test_root_sentinels():
    assert d.stringify(d.UNDEFINED) == "-1"
    assert d.stringify(math.nan) == "-3"
    assert d.stringify(-0.0) == "-6"
    assert d.parse("-1") is d.UNDEFINED
    assert d.parse("-4") == math.inf
    with pytest.raises(ValueError, match="Invalid input"):
        d.parse("1")


def test_dates():
    moment = datetime(2026, 12, 20, 6, 30, 15, 123456, tzinfo=UTC)
    text = d.stringify(moment)
    assert text == '[["Date","2026-12-20T06:30:15.123Z"]]'
    assert d.parse(text) == moment.replace(microsecond=123000)
    assert d.stringify(date(999, 2, 3)) == '[["Date","0999-02-03T00:00:00.000Z"]]'
    assert d.parse('[["Date",""]]') == d.JSDate("")
    assert d.stringify(d.JSDate("")) == '[["Date",""]]'
    assert d.parse('[["Date","+275760-09-13T00:00:00.000Z"]]') == d.JSDate("+275760-09-13T00:00:00.000Z")


def test_bigints():
    text = d.stringify([d.BigInt(5), 2**70, 5])
    assert text == '[[1,2,3],["BigInt","5"],["BigInt","1180591620717411303424"],5]'
    back = d.parse(text)
    assert back == [5, 2**70, 5] and type(back[0]) is d.BigInt and type(back[2]) is int


def test_sets_maps_and_identity():
    key = {"id": 1}
    m = d.JSMap([(key, "first"), ({"id": 1}, "second")])
    back = roundtrip(m)
    assert isinstance(back, d.JSMap) and len(back) == 2
    assert d.stringify({1: "one"}) == '[["Map",1,2],1,"one"]'
    s = roundtrip({"b", "a"})
    assert isinstance(s, d.JSSet) and s == {"a", "b"}


def test_shared_and_cyclic():
    shared = {"z": 1}
    back = roundtrip([shared, {"y": shared}, shared])
    assert back[0] is back[2] is back[1]["y"]
    node: dict = {"name": "n"}
    node["self"] = node
    assert roundtrip(node)["self"] is not None
    cyclic = roundtrip(node)
    assert cyclic["self"] is cyclic


def test_holes_and_sparse_arrays():
    assert d.stringify([1, d.HOLE, 3]) == "[[1,-2,2],1,3]"
    assert d.parse("[[1,-2,2],1,3]") == [1, d.HOLE, 3]
    sparse = d.SparseArray(1000, {999: "end"})
    text = d.stringify(sparse)
    assert text == '[[-7,1000,999,1],"end"]'
    back = d.parse(text)
    assert back == sparse and back[0] is d.HOLE
    # A list with many holes is written in the sparse form, as devalue does.
    assert d.stringify([d.HOLE] * 20 + ["x"]) == '[[-7,21,20,1],"x"]'


def test_huge_sparse_length_does_not_allocate():
    back = d.parse("[[-7,4294967295,0,1],1]")
    assert back.length == 4294967295 and back.items == {0: 1}


def test_strings_are_safe_in_html():
    text = d.stringify("</script><script>alert(1)</script>\u2028")
    assert "<" not in text
    assert text == '["\\u003C/script>\\u003Cscript>alert(1)\\u003C/script>\\u2028"]'
    assert d.parse(text) == "</script><script>alert(1)</script>\u2028"


def test_regexps_urls_boxed_null_objects():
    text = d.stringify(
        [d.JSRegExp("a/b", "gi"), re.compile("x", re.I), d.URL("http://x/"), d.Boxed(5), d.NullObject(a=1)]
    )
    assert text == (
        '[[1,2,3,4,6],["RegExp","a/b","gi"],["RegExp","x","i"],["URL","http://x/"],["Object",5],5,["null","a",7],1]'
    )
    back = d.parse(text)
    assert back[0] == d.JSRegExp("a/b", "gi") and back[2] == "http://x/" and isinstance(back[2], d.URL)
    assert back[3] == d.Boxed(5) and isinstance(back[4], d.NullObject) and back[4] == {"a": 1}


def test_typed_arrays():
    text = d.stringify([b"\x01\x02", d.TypedArray.of("Float32Array", [1.5]), array.array("h", [1, -2])])
    assert text == (
        '[[1,3,5],["Uint8Array",2],["ArrayBuffer","AQI="],["Float32Array",4],["ArrayBuffer","AADAPw=="],'
        '["Int16Array",6],["ArrayBuffer","AQD+/w=="]]'
    )
    back = d.parse(text)
    assert back[0].tobytes() == b"\x01\x02"
    assert back[1].tolist() == [1.5]
    assert back[2].tolist() == [1, -2]
    buffer = d.ArrayBuffer(bytes(8))
    view = d.TypedArray("Uint8Array", buffer, 2, 4)
    shared = roundtrip([view, d.TypedArray("Float64Array", buffer)])
    assert shared[0].buffer is shared[1].buffer and shared[0].byte_offset == 2
    with pytest.raises(ValueError):
        d.TypedArray("Float64Array", d.ArrayBuffer(bytes(3)))


def test_reducers_and_revivers():
    @dataclass
    class Vector:
        x: float
        y: float

    reducers = {"Vector": lambda v: isinstance(v, Vector) and [v.x, v.y]}
    revivers = {"Vector": lambda xy: Vector(*xy)}
    text = d.stringify([Vector(1, 2), Vector(1, 2)], reducers)
    assert text == '[[1,5],["Vector",2],[3,4],1,2,["Vector",6],[3,4]]'
    back = d.parse(text, revivers)
    assert back == [Vector(1, 2), Vector(1, 2)]


def test_reviver_cycle_is_refused():
    with pytest.raises(ValueError, match="circular"):
        d.parse('[["Custom",0]]', {"Custom": lambda v: v})


def test_unregistered_dataclass_is_a_plain_object():
    @dataclass
    class Point:
        x: int

    assert d.stringify(Point(3)) == '[{"x":1},3]'


def test_errors():
    with pytest.raises(d.DevalueError) as info:
        d.stringify({"a": [object()]})
    assert info.value.path == ".a[0]"
    with pytest.raises(d.DevalueError, match="function"):
        d.stringify(len)
    with pytest.raises(d.DevalueError, match="__proto__"):
        d.stringify({"__proto__": 1})
    for bad in ["[]", "{}", "[1,", '[{"a":"x"}]', '[["Nope"]]', '[{"__proto__":0}]']:
        with pytest.raises(ValueError):
            d.parse(bad)


def test_key_order_matches_javascript():
    assert d.stringify({"b": 1, "10": 2, "2": 3}) == '[{"2":1,"10":2,"b":3},3,2,1]'


def test_js_set_and_map_semantics():
    s = d.JSSet([1, 1.0, "1", True, math.nan, math.nan, None, d.UNDEFINED, d.BigInt(1)])
    assert len(s) == 7
    m = d.JSMap()
    m[-0.0] = "zero"
    assert m[0] == "zero"
    assert list(d.JSSet([3, 1, 2])) == [3, 1, 2]
