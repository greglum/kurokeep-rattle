"""The canonical compact print of a JSON text by the rules of crates/json/README.md, written apart
from the crate: no whitespace, member order and repeated keys kept, numbers as their own text, and
only `"`, `\\` and control bytes below 0x20 escaped."""

from __future__ import annotations

import json
from typing import Any

SHORT = {'"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t"}


class Number:
    def __init__(self, text: str) -> None:
        self.text = text


class Members:
    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        self.pairs = pairs


def reject(constant: str) -> None:
    raise ValueError(f"not JSON: {constant}")


def string(value: str) -> str:
    out = [SHORT.get(c) or (f"\\u{ord(c):04x}" if c < " " else c) for c in value]
    return '"' + "".join(out) + '"'


def show(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, Number):
        return value.text
    if isinstance(value, str):
        return string(value)
    if isinstance(value, Members):
        return "{" + ",".join(f"{string(k)}:{show(v)}" for k, v in value.pairs) + "}"
    return "[" + ",".join(show(item) for item in value) + "]"


def canonical(text: bytes) -> bytes | None:
    """The print, or None where this rule does not settle it: a text that Python's reader refuses,
    or a string with a lone surrogate, which has no UTF-8 form."""
    try:
        value = json.loads(
            text.decode("utf-8"),
            object_pairs_hook=Members,
            parse_int=Number,
            parse_float=Number,
            parse_constant=reject,
        )
        return show(value).encode("utf-8")
    except (ValueError, RecursionError):
        return None
