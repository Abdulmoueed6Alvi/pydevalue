"""Read and write devalue payloads in Python.

devalue (https://github.com/sveltejs/devalue) is the serializer SvelteKit
uses for page data (``__data.json``) and form actions. It keeps dates, Maps,
Sets, bigints, ``undefined``, ``NaN``, typed arrays, and repeated or circular
references that JSON loses. ``pydevalue`` reads and writes the same format,
and :func:`stringify` writes the same text devalue writes.

>>> import pydevalue
>>> from datetime import datetime, timezone
>>> pydevalue.stringify({"when": datetime(2026, 1, 2, tzinfo=timezone.utc), "tags": pydevalue.JSSet(["a"])})
'[{"when":1,"tags":2},["Date","2026-01-02T00:00:00.000Z"],["Set",3],"a"]'
>>> pydevalue.parse('[{"n":1},["BigInt","12345678901234567890"]]')
{'n': BigInt(12345678901234567890)}
"""

from __future__ import annotations

from ._parse import parse, unflatten
from ._stringify import DevalueError, stringify
from ._types import (
    HOLE,
    UNDEFINED,
    URL,
    ArrayBuffer,
    BigInt,
    Boxed,
    Hole,
    JSDate,
    JSMap,
    JSRegExp,
    JSSet,
    NullObject,
    SparseArray,
    Temporal,
    TypedArray,
    Undefined,
    URLSearchParams,
)

__version__ = "0.1.0"

__all__ = [
    "HOLE",
    "UNDEFINED",
    "URL",
    "ArrayBuffer",
    "BigInt",
    "Boxed",
    "DevalueError",
    "Hole",
    "JSDate",
    "JSMap",
    "JSRegExp",
    "JSSet",
    "NullObject",
    "SparseArray",
    "Temporal",
    "TypedArray",
    "URLSearchParams",
    "Undefined",
    "parse",
    "stringify",
    "unflatten",
]
