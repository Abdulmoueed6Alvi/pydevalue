"""Python stand-ins for JavaScript values that JSON cannot carry."""

from __future__ import annotations

import re
import struct
from collections.abc import Iterable, Iterator, Mapping, MutableMapping, MutableSet
from typing import Any, Optional

__all__ = [
    "HOLE",
    "MAX_SAFE_INTEGER",
    "UNDEFINED",
    "ArrayBuffer",
    "BigInt",
    "Boxed",
    "Hole",
    "JSDate",
    "JSMap",
    "JSRegExp",
    "JSSet",
    "NullObject",
    "SparseArray",
    "Temporal",
    "TypedArray",
    "URL",
    "URLSearchParams",
    "Undefined",
]

MAX_SAFE_INTEGER = 2**53 - 1


class _Singleton:
    _name = ""

    def __repr__(self) -> str:
        return self._name

    def __bool__(self) -> bool:
        return False

    def __copy__(self) -> _Singleton:
        return self

    def __deepcopy__(self, memo: Any) -> _Singleton:
        return self


class Undefined(_Singleton):
    """JavaScript's ``undefined``. Use the :data:`UNDEFINED` singleton; ``None`` is ``null``."""

    _name = "UNDEFINED"


class Hole(_Singleton):
    """An empty slot in a JavaScript array (``[1, , 3]``). Use the :data:`HOLE` singleton."""

    _name = "HOLE"


UNDEFINED = Undefined()
HOLE = Hole()


class BigInt(int):
    """An ``int`` that is always sent as a JavaScript ``bigint``.

    Plain ``int`` values outside JavaScript's safe range are sent as bigints
    too. Bigints read from a payload come back as ``BigInt``.
    """

    def __repr__(self) -> str:
        return f"BigInt({int(self)})"


class URL(str):
    """A ``str`` that is sent as a JavaScript ``URL``."""

    def __repr__(self) -> str:
        return f"URL({str.__repr__(self)})"


class URLSearchParams(str):
    """A ``str`` (the query string) that is sent as ``URLSearchParams``."""

    def __repr__(self) -> str:
        return f"URLSearchParams({str.__repr__(self)})"


class JSDate(str):
    """A JavaScript date Python's ``datetime`` cannot hold: an invalid date
    (``""``) or one outside years 1-9999. It keeps the ISO text as sent."""

    def __repr__(self) -> str:
        return f"JSDate({str.__repr__(self)})"


class Temporal:
    """A Temporal value (``Temporal.PlainDate`` and so on), kept as its kind and text."""

    __slots__ = ("kind", "text")

    KINDS = (
        "Temporal.Duration",
        "Temporal.Instant",
        "Temporal.PlainDate",
        "Temporal.PlainTime",
        "Temporal.PlainDateTime",
        "Temporal.PlainMonthDay",
        "Temporal.PlainYearMonth",
        "Temporal.ZonedDateTime",
    )

    def __init__(self, kind: str, text: str) -> None:
        if kind not in self.KINDS:
            raise ValueError(f"unknown Temporal kind: {kind!r}")
        self.kind = kind
        self.text = text

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Temporal) and (self.kind, self.text) == (other.kind, other.text)

    def __hash__(self) -> int:
        return hash((self.kind, self.text))

    def __repr__(self) -> str:
        return f"Temporal({self.kind!r}, {self.text!r})"


class Boxed:
    """A boxed primitive, such as ``new Number(5)`` or ``Object(1n)``."""

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Boxed) and self.value == other.value

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"Boxed({self.value!r})"


class NullObject(dict):  # type: ignore[type-arg]
    """A ``dict`` that stands for an object made with ``Object.create(null)``."""

    def __repr__(self) -> str:
        return f"NullObject({dict.__repr__(self)})"


class JSRegExp:
    """A JavaScript regular expression: its ``source`` and ``flags``."""

    __slots__ = ("flags", "source")

    def __init__(self, source: str, flags: str = "") -> None:
        self.source = source
        self.flags = flags

    @classmethod
    def from_pattern(cls, pattern: re.Pattern[str]) -> JSRegExp:
        """Make one from a compiled Python pattern (i, m and s flags carry over)."""
        flags = ""
        if pattern.flags & re.IGNORECASE:
            flags += "i"
        if pattern.flags & re.MULTILINE:
            flags += "m"
        if pattern.flags & re.DOTALL:
            flags += "s"
        return cls(_escape_slashes(pattern.pattern) or "(?:)", flags)

    def to_pattern(self) -> re.Pattern[str]:
        """Compile with Python's :mod:`re` (best effort: the syntax is not translated)."""
        flags = 0
        if "i" in self.flags:
            flags |= re.IGNORECASE
        if "m" in self.flags:
            flags |= re.MULTILINE
        if "s" in self.flags:
            flags |= re.DOTALL
        return re.compile("" if self.source == "(?:)" else self.source, flags)

    def __str__(self) -> str:
        return f"/{self.source}/{self.flags}"

    def __repr__(self) -> str:
        return f"JSRegExp({self.source!r}, {self.flags!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, JSRegExp) and (self.source, self.flags) == (other.source, other.flags)

    def __hash__(self) -> int:
        return hash((self.source, self.flags))


def _escape_slashes(source: str) -> str:
    out = []
    escaped = in_class = False
    for ch in source:
        if escaped:
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "[":
            in_class = True
        elif ch == "]":
            in_class = False
        elif ch == "/" and not in_class:
            out.append("\\")
        out.append(ch)
    return "".join(out)


def same_value_zero_key(value: Any) -> tuple[Any, ...]:
    """A dict key that compares the way JavaScript's Map and Set compare.

    Strings, numbers, booleans, null, undefined and bigints compare by value
    (NaN equals NaN, -0 equals 0); everything else compares by identity.
    """
    t = type(value)
    if t is str:
        return ("s", value)
    if t is bool:
        return ("b", value)
    if t is int:
        return ("n", value) if -MAX_SAFE_INTEGER <= value <= MAX_SAFE_INTEGER else ("big", value)
    if t is float:
        return ("nan",) if value != value else ("n", value)
    if t is BigInt:
        return ("big", int(value))
    if value is None:
        return ("null",)
    if value is UNDEFINED:
        return ("undefined",)
    return ("id", id(value))


class JSMap(MutableMapping[Any, Any]):
    """An ordered map with JavaScript ``Map`` semantics: any value can be a
    key; strings, numbers, booleans, ``None`` and bigints match by value,
    other keys by identity."""

    __slots__ = ("_index", "_keys", "_values")

    def __init__(self, items: Optional[Iterable[Any]] = None) -> None:
        self._keys: list[Any] = []
        self._values: list[Any] = []
        self._index: dict[tuple[Any, ...], int] = {}
        if items is not None:
            pairs = items.items() if isinstance(items, Mapping) else items
            for key, value in pairs:
                self[key] = value

    def __getitem__(self, key: Any) -> Any:
        return self._values[self._index[same_value_zero_key(key)]]

    def __setitem__(self, key: Any, value: Any) -> None:
        if type(key) is float and key == 0:
            key = 0.0
        k = same_value_zero_key(key)
        position = self._index.get(k)
        if position is None:
            self._index[k] = len(self._keys)
            self._keys.append(key)
            self._values.append(value)
        else:
            self._values[position] = value

    def __delitem__(self, key: Any) -> None:
        position = self._index.pop(same_value_zero_key(key))
        del self._keys[position]
        del self._values[position]
        for k, p in self._index.items():
            if p > position:
                self._index[k] = p - 1

    def __contains__(self, key: object) -> bool:
        return same_value_zero_key(key) in self._index

    def __iter__(self) -> Iterator[Any]:
        return iter(list(self._keys))

    def __len__(self) -> int:
        return len(self._keys)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Mapping) or len(other) != len(self):
            return False
        try:
            return all(k in other and other[k] == v for k, v in self.items())
        except TypeError:
            return False

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        inner = ", ".join(f"({k!r}, {v!r})" for k, v in zip(self._keys, self._values, strict=True))
        return f"JSMap([{inner}])"


class JSSet(MutableSet[Any]):
    """An ordered set with JavaScript ``Set`` semantics (see :class:`JSMap`)."""

    __slots__ = ("_index", "_items")

    def __init__(self, items: Optional[Iterable[Any]] = None) -> None:
        self._items: list[Any] = []
        self._index: dict[tuple[Any, ...], int] = {}
        if items is not None:
            for item in items:
                self.add(item)

    def add(self, value: Any) -> None:
        if type(value) is float and value == 0:
            value = 0.0
        k = same_value_zero_key(value)
        if k not in self._index:
            self._index[k] = len(self._items)
            self._items.append(value)

    def discard(self, value: Any) -> None:
        position = self._index.pop(same_value_zero_key(value), None)
        if position is None:
            return
        del self._items[position]
        for k, p in self._index.items():
            if p > position:
                self._index[k] = p - 1

    def __contains__(self, value: object) -> bool:
        return same_value_zero_key(value) in self._index

    def __iter__(self) -> Iterator[Any]:
        return iter(list(self._items))

    def __len__(self) -> int:
        return len(self._items)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, (JSSet, set, frozenset)) or len(other) != len(self):
            return False
        try:
            return all(item in other for item in self._items)
        except TypeError:
            return False

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"JSSet({self._items!r})"


class SparseArray:
    """A JavaScript array with a ``length`` and only some slots filled.

    devalue sends very sparse arrays this way. ``items`` maps the filled
    indices to their values; every other slot is a hole.
    """

    __slots__ = ("items", "length")

    def __init__(self, length: int, items: Optional[Mapping[int, Any]] = None) -> None:
        self.length = length
        self.items: dict[int, Any] = dict(items or {})

    def __len__(self) -> int:
        return self.length

    def __getitem__(self, index: int) -> Any:
        if not 0 <= index < self.length:
            raise IndexError(index)
        return self.items.get(index, HOLE)

    def __setitem__(self, index: int, value: Any) -> None:
        if index < 0:
            raise IndexError(index)
        if index >= self.length:
            self.length = index + 1
        self.items[index] = value

    def to_list(self) -> list[Any]:
        """The array as a list with :data:`HOLE` in the empty slots."""
        return [self.items.get(i, HOLE) for i in range(self.length)]

    def __eq__(self, other: object) -> bool:
        return isinstance(other, SparseArray) and self.length == other.length and self.items == other.items

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"SparseArray({self.length}, {self.items!r})"


class ArrayBuffer:
    """A JavaScript ArrayBuffer: a mutable block of bytes that typed arrays can share."""

    __slots__ = ("data",)

    def __init__(self, data: bytes | bytearray = b"") -> None:
        self.data = bytearray(data)

    def __len__(self) -> int:
        return len(self.data)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, ArrayBuffer) and self.data == other.data

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"ArrayBuffer({bytes(self.data)!r})"


_ELEMENT = {
    "Int8Array": (1, "b"),
    "Uint8Array": (1, "B"),
    "Uint8ClampedArray": (1, "B"),
    "Int16Array": (2, "h"),
    "Uint16Array": (2, "H"),
    "Float16Array": (2, "e"),
    "Int32Array": (4, "i"),
    "Uint32Array": (4, "I"),
    "Float32Array": (4, "f"),
    "Float64Array": (8, "d"),
    "BigInt64Array": (8, "q"),
    "BigUint64Array": (8, "Q"),
    "DataView": (1, "B"),
}


class TypedArray:
    """A typed array (or DataView): a view of ``length`` elements of an
    :class:`ArrayBuffer`, starting at ``byte_offset``.

    ``TypedArray.of("Float32Array", [1.5, 2])`` makes one with its own
    buffer; ``tolist()`` reads the numbers (little-endian, as on every
    common platform), ``tobytes()`` the bytes it covers.
    """

    __slots__ = ("buffer", "byte_offset", "kind", "length")

    def __init__(self, kind: str, buffer: ArrayBuffer, byte_offset: int = 0, length: Optional[int] = None) -> None:
        if kind not in _ELEMENT:
            raise ValueError(f"unknown typed array kind: {kind!r}")
        size = _ELEMENT[kind][0]
        if byte_offset % size:
            raise ValueError(f"start offset of {kind} should be a multiple of {size}")
        if length is None:
            if (len(buffer) - byte_offset) % size:
                raise ValueError(f"byte length of {kind} should be a multiple of {size}")
            length = (len(buffer) - byte_offset) // size
        if byte_offset < 0 or length < 0 or byte_offset + length * size > len(buffer):
            raise ValueError(f"invalid {kind} length")
        self.kind = kind
        self.buffer = buffer
        self.byte_offset = byte_offset
        self.length = length

    @classmethod
    def of(cls, kind: str, values: Iterable[Any]) -> TypedArray:
        """A new typed array of ``kind`` holding ``values``, with its own buffer."""
        if kind not in _ELEMENT:
            raise ValueError(f"unknown typed array kind: {kind!r}")
        items = [int(v) if kind.startswith("Big") else v for v in values]
        code = _ELEMENT[kind][1]
        if kind == "Uint8ClampedArray":
            items = [min(255, max(0, round(v))) for v in items]
        data = struct.pack(f"<{len(items)}{code}", *items)
        return cls(kind, ArrayBuffer(data))

    @property
    def byte_length(self) -> int:
        return self.length * _ELEMENT[self.kind][0]

    def tobytes(self) -> bytes:
        return bytes(self.buffer.data[self.byte_offset : self.byte_offset + self.byte_length])

    def tolist(self) -> list[Any]:
        size, code = _ELEMENT[self.kind]
        values = list(struct.unpack(f"<{self.length}{code}", self.tobytes()))
        if self.kind.startswith("Big"):
            return [BigInt(v) for v in values]
        return values

    def __len__(self) -> int:
        return self.length

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TypedArray) and self.kind == other.kind and self.tobytes() == other.tobytes()

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"TypedArray({self.kind!r}, {self.tolist()!r})"
