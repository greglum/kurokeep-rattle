"""What a double says: pure functions from request to text, JSON, tool arguments and vectors."""

import hashlib
import math
import re

DEFAULT_DIMENSIONS = 64
_DIMS_IN_MODEL = re.compile(r"dim-(\d+)")


def count_tokens(text):
    """One token per whitespace separated word. Simple, so a case can predict it."""
    return len(text.split())


def text_of(content):
    """Flatten a string or a list of text parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and "text" in p)
    return ""


def echo(text):
    return f"Echo: {text}"


def clip(text, max_tokens, stops):
    """Apply stop strings, then the token cap. Returns (text, cut_by) with cut_by None, stop or length."""
    cut_by = None
    for stop in stops or []:
        at = text.find(stop)
        if stop and at >= 0:
            text, cut_by = text[:at], "stop"
    words = text.split(" ")
    if max_tokens and len(words) > max_tokens:
        text, cut_by = " ".join(words[:max_tokens]), "length"
    return text, cut_by


def pieces(text):
    """Stream deltas: one word at a time, spaces kept, so the pieces join back to the text."""
    return re.findall(r"\S+\s*|\s+", text) or [""]


def from_schema(schema):
    """The smallest value that fits a JSON schema, always the same one."""
    if not isinstance(schema, dict):
        return None
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if schema.get(key):
            return from_schema(schema[key][0])
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = kind[0] if kind else None
    if kind == "object" or "properties" in schema:
        return {name: from_schema(sub) for name, sub in schema.get("properties", {}).items()}
    if kind == "array":
        return [from_schema(schema.get("items", {}))] * max(1, schema.get("minItems", 1))
    if kind == "integer":
        return int(schema.get("minimum", 7))
    if kind == "number":
        return schema.get("minimum", 1.5)
    if kind == "boolean":
        return True
    if kind == "null":
        return None
    return "sample"


def dimensions_for(model, asked):
    if asked:
        return int(asked)
    found = _DIMS_IN_MODEL.search(model or "")
    return int(found.group(1)) if found else DEFAULT_DIMENSIONS


def vector(text, dimensions):
    """A unit vector derived from the text by SHA-256."""
    raw = []
    block = 0
    while len(raw) < dimensions:
        digest = hashlib.sha256(f"{block}:{text}".encode()).digest()
        raw += [b / 127.5 - 1.0 for b in digest]
        block += 1
    raw = raw[:dimensions]
    size = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [round(v / size, 6) for v in raw]
