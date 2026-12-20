"""JSON text the way JavaScript writes and reads it."""

from __future__ import annotations

import json
import math
import re
from typing import Any

from ._types import MAX_SAFE_INTEGER

_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_encode_string = json.JSONEncoder(ensure_ascii=False).encode
_RAW = re.compile("[<\u2028\u2029]")
_RAW_ESCAPES = {"<": "\\u003C", "\u2028": "\\u2028", "\u2029": "\\u2029"}


def js_number(value: float) -> str:
    """Format a number the way JavaScript's ``String(number)`` does."""
    if value != value:
        return "NaN"
    if math.isinf(value):
        return "Infinity" if value > 0 else "-Infinity"
    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    text = repr(abs(float(value)))
    if "e" in text:
        mantissa, exp_text = text.split("e")
        exponent = int(exp_text)
    else:
        mantissa, exponent = text, 0
    whole, _, frac = mantissa.partition(".")
    if frac == "0":
        frac = ""
    digits = whole + frac
    point = len(whole) + exponent
    stripped = digits.lstrip("0")
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip("0") or "0"
    k, n = len(digits), point
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e > 0 else "-") + str(abs(e))
    return sign + out


def json_string(value: str) -> str:
    """``JSON.stringify(value)``."""
    text: str = _encode_string(value)
    if _LONE_SURROGATE.search(text):
        text = _LONE_SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", text)
    return text


def devalue_string(value: str) -> str:
    """devalue's string quoting: JSON, plus ``<``, U+2028 and U+2029 escaped."""
    return _RAW.sub(lambda m: _RAW_ESCAPES[m.group()], json_string(value))


def _parse_int(text: str) -> Any:
    number = int(text)
    return number if -MAX_SAFE_INTEGER <= number <= MAX_SAFE_INTEGER else float(number)


def _parse_constant(name: str) -> Any:
    raise ValueError(f"invalid JSON: {name}")


def loads(text: str | bytes) -> Any:
    """``JSON.parse``: integers too big for a JavaScript number become floats."""
    return json.loads(text, parse_int=_parse_int, parse_constant=_parse_constant)
