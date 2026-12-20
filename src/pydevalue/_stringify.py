"""``stringify``: a port of devalue's stringify (https://github.com/sveltejs/devalue)."""

from __future__ import annotations

import array
import base64
import dataclasses
import math
import re
from collections.abc import Callable, Mapping
from datetime import date, datetime, timezone
from typing import Any, Optional

from ._json import devalue_string, js_number
from ._types import (
    HOLE,
    MAX_SAFE_INTEGER,
    UNDEFINED,
    URL,
    ArrayBuffer,
    BigInt,
    Boxed,
    JSDate,
    JSMap,
    JSRegExp,
    JSSet,
    NullObject,
    SparseArray,
    Temporal,
    TypedArray,
    URLSearchParams,
)

__all__ = ["DevalueError", "stringify"]

UNDEFINED_INDEX = -1
HOLE_INDEX = -2
NAN_INDEX = -3
POSITIVE_INFINITY_INDEX = -4
NEGATIVE_INFINITY_INDEX = -5
NEGATIVE_ZERO_INDEX = -6
SPARSE_INDEX = -7

_IDENTIFIER = re.compile(r"^[a-zA-Z_$][a-zA-Z_$0-9]*$")
_ARRAY_TYPECODES = {
    "b": "Int8Array",
    "B": "Uint8Array",
    "h": "Int16Array",
    "H": "Uint16Array",
    "f": "Float32Array",
    "d": "Float64Array",
    "q": "BigInt64Array",
    "Q": "BigUint64Array",
}


class DevalueError(Exception):
    """Raised for values devalue cannot write. ``path`` says where the value
    sits (such as ``.users[0].avatar``), ``value`` is the value itself."""

    def __init__(self, message: str, path: str, value: Any, root: Any) -> None:
        super().__init__(message)
        self.path = path
        self.value = value
        self.root = root


def _is_array_index(key: str) -> bool:
    if not key or not key.isdigit() or not key.isascii():
        return False
    if len(key) > 1 and key[0] == "0":
        return False
    return int(key) <= 2**32 - 2


def js_key_order(keys: list[str]) -> list[str]:
    """Keys in the order ``Object.keys`` gives them: array indices first, ascending."""
    indices = [k for k in keys if _is_array_index(k)]
    if not indices:
        return keys
    indices.sort(key=int)
    return indices + [k for k in keys if not _is_array_index(k)]


def _js_truthy(value: Any) -> bool:
    if value is None or value is False or value is UNDEFINED:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return not (value == 0 or value != value)
    if isinstance(value, str):
        return value != ""
    return True


def _iso(value: date) -> str:
    if isinstance(value, datetime):
        moment = value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
    else:
        moment = datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    ms = moment.microsecond // 1000
    return f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}T{moment:%H:%M:%S}.{ms:03d}Z"


def _identity(value: Any) -> Any:
    """The key devalue's ``Map`` would use: primitives by value, objects by identity."""
    t = type(value)
    if t is str:
        return ("s", value)
    if t is bool:
        return ("b", value)
    if t is int:
        return ("n", value) if -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER else ("big", value)
    if t is float:
        return ("n", value)
    if t is BigInt:
        return ("big", int(value))
    if value is None:
        return ("null",)
    return ("id", id(value))


def _typed_array_of(value: Any) -> TypedArray:
    if isinstance(value, TypedArray):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        return TypedArray("Uint8Array", ArrayBuffer(bytes(value)))
    code = value.typecode
    if code in ("i", "l"):
        kind = "Int32Array" if value.itemsize == 4 else "BigInt64Array"
    elif code in ("I", "L"):
        kind = "Uint32Array" if value.itemsize == 4 else "BigUint64Array"
    elif code in _ARRAY_TYPECODES:
        kind = _ARRAY_TYPECODES[code]
    else:
        raise TypeError(f"array typecode {code!r} has no JavaScript typed array")
    return TypedArray.of(kind, value.tolist())


def stringify(value: Any, reducers: Optional[Mapping[str, Callable[[Any], Any]]] = None) -> str:
    """Turn ``value`` into a JSON string that ``devalue.parse`` (or :func:`parse`) reads.

    ``reducers`` maps a type name to a function that returns something truthy
    for values of that type (written as ``[name, that]``) and something falsy
    otherwise, like devalue's reducers.
    """
    stringified: list[str] = []
    indexes: dict[Any, int] = {}
    keep: list[Any] = []
    custom = list((reducers or {}).items())
    keys: list[Any] = []

    def error(message: str, thing: Any) -> DevalueError:
        parts = []
        i = 0
        while i < len(keys):
            segment = keys[i]
            if segment is _MAP_KEY:
                i += 1
                key = keys[i]
                primitive = key is None or isinstance(key, (str, int, float, bool))
                parts.append(f".get({_primitive(key) if primitive else '...'})")
            elif isinstance(segment, int):
                parts.append(f"[{segment}]")
            elif _IDENTIFIER.match(segment):
                parts.append("." + segment)
            else:
                parts.append("[" + devalue_string(segment) + "]")
            i += 1
        return DevalueError(message, "".join(parts), thing, value)

    def flatten(thing: Any) -> int:
        if thing is UNDEFINED:
            return UNDEFINED_INDEX
        if isinstance(thing, float) and not isinstance(thing, bool):
            if thing != thing:
                return NAN_INDEX
            if thing == math.inf:
                return POSITIVE_INFINITY_INDEX
            if thing == -math.inf:
                return NEGATIVE_INFINITY_INDEX
            if thing == 0 and math.copysign(1.0, thing) < 0:
                return NEGATIVE_ZERO_INDEX
        ident = _identity(thing)
        if ident in indexes:
            return indexes[ident]
        index = len(stringified)
        stringified.append("")
        indexes[ident] = index
        keep.append(thing)

        for key, fn in custom:
            reduced = fn(thing)
            if _js_truthy(reduced):
                stringified[index] = f"[{devalue_string(key)},{flatten(reduced)}]"
                return index

        stringified[index] = write(thing)
        return index

    def write(thing: Any) -> str:
        if thing is None or isinstance(thing, (bool, int, float)) or type(thing) is str:
            return _primitive(thing)
        if isinstance(thing, Boxed):
            return f'["Object",{flatten(thing.value)}]'
        if isinstance(thing, JSDate):
            return f'["Date",{devalue_string(str(thing))}]'
        if isinstance(thing, date):
            return f'["Date","{_iso(thing)}"]'
        if isinstance(thing, URL):
            return f'["URL",{devalue_string(str(thing))}]'
        if isinstance(thing, URLSearchParams):
            return f'["URLSearchParams",{devalue_string(str(thing))}]'
        if isinstance(thing, (JSRegExp, re.Pattern)):
            regexp = thing if isinstance(thing, JSRegExp) else JSRegExp.from_pattern(thing)
            if regexp.flags:
                return f'["RegExp",{devalue_string(regexp.source)},"{regexp.flags}"]'
            return f'["RegExp",{devalue_string(regexp.source)}]'
        if isinstance(thing, Temporal):
            return f'["{thing.kind}",{devalue_string(thing.text)}]'
        if isinstance(thing, (JSSet, set, frozenset)):
            out = '["Set"'
            for item in thing:
                out += f",{flatten(item)}"
            return out + "]"
        if isinstance(thing, JSMap) or (isinstance(thing, dict) and not all(isinstance(k, str) for k in thing)):
            out = '["Map"'
            for k, v in list(thing.items()):
                keys.extend((_MAP_KEY, k))
                out += f",{flatten(k)},{flatten(v)}"
                del keys[-2:]
            return out + "]"
        if isinstance(thing, ArrayBuffer):
            return f'["ArrayBuffer","{base64.b64encode(bytes(thing.data)).decode("ascii")}"]'
        if isinstance(thing, (TypedArray, bytes, bytearray, memoryview, array.array)):
            view = _typed_array_of(thing)
            out = f'["{view.kind}",{flatten(view.buffer)}'
            if view.byte_length != len(view.buffer):
                out += f",{view.byte_offset},{view.length}"
            return out + "]"
        if isinstance(thing, (list, tuple, SparseArray)):
            return write_array(thing)
        if isinstance(thing, dict):
            items = [(k, thing[k]) for k in js_key_order(list(thing))]
            if isinstance(thing, NullObject):
                out = '["null"'
                for k, v in items:
                    if k == "__proto__":
                        raise error("Cannot stringify objects with __proto__ keys", thing)
                    keys.append(k)
                    out += f",{devalue_string(k)},{flatten(v)}"
                    keys.pop()
                return out + "]"
            parts = []
            for k, v in items:
                if k == "__proto__":
                    raise error("Cannot stringify objects with __proto__ keys", thing)
                keys.append(k)
                parts.append(f"{devalue_string(k)}:{flatten(v)}")
                keys.pop()
            return "{" + ",".join(parts) + "}"
        if dataclasses.is_dataclass(thing) and not isinstance(thing, type):
            fields = {f.name: getattr(thing, f.name) for f in dataclasses.fields(thing)}
            return write(fields)
        if callable(thing):
            raise error("Cannot stringify a function", thing)
        raise error("Cannot stringify arbitrary non-POJOs", thing)

    def write_array(thing: Any) -> str:
        if isinstance(thing, SparseArray):
            length = thing.length

            def has(i: int) -> bool:
                return i in thing.items

            def get(i: int) -> Any:
                return thing.items[i]

            def populated() -> list[int]:
                return sorted(thing.items)
        else:
            length = len(thing)

            def has(i: int) -> bool:
                return thing[i] is not HOLE

            def get(i: int) -> Any:
                return thing[i]

            def populated() -> list[int]:
                return [i for i, v in enumerate(thing) if v is not HOLE]

        parts: list[str] = []
        mostly_dense = False
        i = 0
        while i < length:
            if has(i):
                keys.append(i)
                parts.append(str(flatten(get(i))))
                keys.pop()
            elif mostly_dense:
                parts.append(str(HOLE_INDEX))
            else:
                filled = populated()
                digits = len(str(length))
                hole_cost = (length - len(filled)) * 3
                sparse_cost = 4 + digits + len(filled) * (digits + 1)
                if hole_cost > sparse_cost:
                    out = f"[{SPARSE_INDEX},{length}"
                    for key in filled:
                        keys.append(key)
                        out += f",{key},{flatten(get(key))}"
                        keys.pop()
                    return out + "]"
                mostly_dense = True
                parts.append(str(HOLE_INDEX))
            i += 1
        return "[" + ",".join(parts) + "]"

    index = flatten(value)
    if index < 0:
        return str(index)
    return "[" + ",".join(stringified) + "]"


_MAP_KEY = object()


def _primitive(thing: Any) -> str:
    if thing is None:
        return "null"
    if thing is True:
        return "true"
    if thing is False:
        return "false"
    if isinstance(thing, str):
        return devalue_string(thing)
    if type(thing) is BigInt or (isinstance(thing, int) and not -MAX_SAFE_INTEGER <= thing <= MAX_SAFE_INTEGER):
        return f'["BigInt","{int(thing)}"]'
    if isinstance(thing, int):
        return str(int(thing))
    if isinstance(thing, float) and thing == 0 and math.copysign(1.0, thing) < 0:
        return str(NEGATIVE_ZERO_INDEX)
    return js_number(float(thing))
