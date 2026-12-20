"""``parse`` / ``unflatten``: a port of devalue's parse (https://github.com/sveltejs/devalue)."""

from __future__ import annotations

import base64
import binascii
import math
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import Any, Optional, Union

from ._json import loads
from ._types import (
    HOLE,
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

__all__ = ["parse", "unflatten"]

_ISO_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})\.(\d{3})Z$")
_SENTINELS: dict[int, Any] = {-1: UNDEFINED, -3: math.nan, -4: math.inf, -5: -math.inf, -6: -0.0}
_MAX_ARRAY_LEN = 2**32 - 1
_TYPED = {
    "Int8Array", "Uint8Array", "Uint8ClampedArray", "Int16Array", "Uint16Array", "Float16Array",
    "Int32Array", "Uint32Array", "Float32Array", "Float64Array", "BigInt64Array", "BigUint64Array", "DataView",
}  # fmt: skip


def _invalid() -> ValueError:
    return ValueError("Invalid input")


def _is_index(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value == value
        and not math.isinf(value)
        and value == int(value)
    )


def _parse_date(text: Any) -> Any:
    """``new Date(text)``: a UTC ``datetime``, or a :class:`JSDate` when Python cannot hold it."""
    if isinstance(text, str):
        match = _ISO_RE.match(text)
        if match:
            year, month, day, hour, minute, second, ms = (int(g) for g in match.groups())
            try:
                return datetime(year, month, day, hour, minute, second, ms * 1000, tzinfo=timezone.utc)
            except ValueError:
                pass
        candidate = text.strip()
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            return JSDate(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    return JSDate("" if text is None else str(text))


def _bigint(text: Any) -> BigInt:
    if isinstance(text, str):
        t = text.strip()
        if t == "":
            return BigInt(0)
        try:
            return BigInt(int(t, 0))
        except ValueError:
            pass
    elif _is_index(text) or (isinstance(text, (int, float)) and text == int(text)):
        return BigInt(int(text))
    raise ValueError(f"Cannot convert {text!r} to a BigInt")


def parse(text: Union[str, bytes], revivers: Optional[Mapping[str, Callable[[Any], Any]]] = None) -> Any:
    """Rebuild a value written by ``devalue.stringify`` (or :func:`stringify`).

    ``revivers`` maps a custom type name to a function that rebuilds it from
    the value its reducer returned.
    """
    return unflatten(loads(text), revivers)


def unflatten(parsed: Any, revivers: Optional[Mapping[str, Callable[[Any], Any]]] = None) -> Any:
    """Rebuild a value from devalue's already-parsed JSON (a list, or a negative number)."""
    if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
        if _is_index(parsed) and int(parsed) in _SENTINELS:
            return _SENTINELS[int(parsed)]
        raise _invalid()
    if not isinstance(parsed, list) or not parsed:
        raise _invalid()

    values: list[Any] = parsed
    hydrated: dict[int, Any] = {}
    hydrating: set[int] = set()

    def get_raw(index: Any) -> Any:
        if not _is_index(index) or index < 0 or index >= len(values):
            raise _invalid()
        return values[int(index)]

    def hydrate(index: Any) -> Any:
        if not isinstance(index, (int, float)) or isinstance(index, bool):
            raise _invalid()
        if _is_index(index) and int(index) in _SENTINELS:
            return _SENTINELS[int(index)]
        if not _is_index(index) or index < 0:
            return UNDEFINED  # values[index] is undefined in JavaScript
        index = int(index)
        if index in hydrated:
            return hydrated[index]
        if index >= len(values):
            raise _invalid()

        value = values[index]
        if not isinstance(value, (list, dict)):
            hydrated[index] = value
            return value

        if isinstance(value, dict):
            obj: dict[str, Any] = {}
            hydrated[index] = obj
            for key in _js_keys(value):
                if key == "__proto__":
                    raise ValueError("Cannot parse an object with a `__proto__` property")
                obj[key] = hydrate(value[key])
            return obj

        if value and isinstance(value[0], str):
            kind = value[0]
            reviver = revivers.get(kind) if revivers else None
            if reviver is not None:
                i = value[1] if len(value) > 1 else UNDEFINED
                if not isinstance(i, (int, float)) or isinstance(i, bool):
                    values.append(i)
                    i = len(values) - 1
                if _is_index(i) and int(i) in hydrated:
                    hydrated[index] = reviver(hydrated[int(i)])
                    return hydrated[index]
                slot = int(i) if _is_index(i) else -1
                if slot in hydrating:
                    raise ValueError("Invalid circular reference")
                hydrating.add(slot)
                hydrated[index] = reviver(hydrate(i))
                hydrating.discard(slot)
                return hydrated[index]
            if kind == "Set":
                result_set = JSSet()
                hydrated[index] = result_set
                for n in value[1:]:
                    result_set.add(hydrate(n))
                return result_set
            if kind == "Map":
                result_map = JSMap()
                hydrated[index] = result_map
                for j in range(1, len(value), 2):
                    result_map[hydrate(value[j])] = hydrate(value[j + 1] if j + 1 < len(value) else UNDEFINED)
                return result_map
            if kind == "null":
                null_obj = NullObject()
                hydrated[index] = null_obj
                for j in range(1, len(value), 2):
                    key = value[j]
                    if not isinstance(key, str):
                        raise ValueError("Cannot parse an object with a non-string key")
                    if key == "__proto__":
                        raise ValueError("Cannot parse an object with a `__proto__` property")
                    null_obj[key] = hydrate(value[j + 1] if j + 1 < len(value) else UNDEFINED)
                return null_obj
            hydrated[index] = revive_builtin(kind, value)
            return hydrated[index]

        if value and value[0] == -7:
            length: Any = value[1] if len(value) > 1 else None
            if not _is_index(length) or not 0 <= length <= _MAX_ARRAY_LEN:
                raise _invalid()
            sparse = SparseArray(int(length))
            hydrated[index] = sparse
            for j in range(2, len(value), 2):
                idx = value[j]
                if not _is_index(idx) or not 0 <= idx < length:
                    raise _invalid()
                sparse.items[int(idx)] = hydrate(value[j + 1] if j + 1 < len(value) else UNDEFINED)
            return sparse

        array: list[Any] = [HOLE] * len(value)
        hydrated[index] = array
        for j, n in enumerate(value):
            if n == -2 and not isinstance(n, bool):
                continue
            array[j] = hydrate(n)
        return array

    def revive_builtin(kind: str, value: list[Any]) -> Any:
        arg: Any = value[1] if len(value) > 1 else UNDEFINED
        if kind == "Date":
            return _parse_date(arg)
        if kind == "RegExp":
            flags = value[2] if len(value) > 2 else ""
            return JSRegExp(str(arg), "" if flags is UNDEFINED else str(flags))
        if kind == "Object":
            boxable = _is_index(arg) and int(arg) in (-3, -4, -5, -6)
            if not boxable:
                wrapped = get_raw(arg)
                is_bigint = isinstance(wrapped, list) and wrapped[:1] == ["BigInt"]
                if (wrapped is None or isinstance(wrapped, (list, dict))) and not is_bigint:
                    raise _invalid()
            return Boxed(hydrate(arg))
        if kind == "BigInt":
            return _bigint(arg)
        if kind in _TYPED:
            raw = get_raw(arg)
            if not isinstance(raw, list) or raw[:1] != ["ArrayBuffer"]:
                raise _invalid()
            buffer = hydrate(arg)
            if not isinstance(buffer, ArrayBuffer):
                raise _invalid()
            if len(value) > 2:
                offset = value[2]
                length = value[3] if len(value) > 3 else None
                return TypedArray(kind, buffer, int(offset), None if length is None else int(length))
            return TypedArray(kind, buffer)
        if kind == "ArrayBuffer":
            if not isinstance(arg, str):
                raise ValueError("Invalid ArrayBuffer encoding")
            try:
                data = base64.b64decode(arg + "=" * (-len(arg) % 4))
            except binascii.Error as exc:
                raise ValueError("Invalid ArrayBuffer encoding") from exc
            return ArrayBuffer(data)
        if kind == "URL":
            return URL(arg)
        if kind == "URLSearchParams":
            return URLSearchParams(arg)
        if kind.startswith("Temporal.") and kind in Temporal.KINDS:
            return Temporal(kind, str(arg))
        raise ValueError(f"Unknown type {kind}")

    return hydrate(0)


def _is_array_index(key: str) -> bool:
    if not key or not key.isdigit() or not key.isascii():
        return False
    if len(key) > 1 and key[0] == "0":
        return False
    return int(key) <= 2**32 - 2


def _js_keys(obj: dict[str, Any]) -> list[str]:
    keys = list(obj)
    indices = [k for k in keys if _is_array_index(k)]
    if not indices:
        return keys
    indices.sort(key=int)
    return indices + [k for k in keys if not _is_array_index(k)]
