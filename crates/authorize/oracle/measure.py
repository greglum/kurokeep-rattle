"""How a stored JSON value is measured, as the earlier gateway counts it.

    python3 measure.py          measures examples whose sizes are known, and fails if one differs
    python3 measure.py FILE     prints depth, nodes and full size of the JSON in a file

This is a translation of `fits_expanded_bytes`, `expansion` and `number_expansion` in
resources/src/mcp/schema_check/validate.rs, 73 to 160, at revision bc347fc9, with that gateway's `crates/` before it. It
is not that code. The first examples below are from that gateway's own tests, and the others are its limits worked out
by hand. The size as the store writes the value (`octet_length` of `jsonb::text`) is the store's to give.
"""

import json
import sys
from pathlib import Path

MOST = 2**64 - 1
# An exponent that does not fit is refused there, and so is a count that does.
SMALLEST, LARGEST = -(2**63), 2**63 - 1


class Written(str):
    """A number, as its text."""


def read(text):
    return json.loads(text, parse_int=Written, parse_float=Written, object_pairs_hook=lambda pairs: dict(pairs))


def compact(value):
    """The shortest text. Numbers stay as they were written, but a `+` is put after an `e` that has no sign."""
    if isinstance(value, Written):
        head, e, tail = value.lower().partition("e")
        return head + e + (tail if not e or tail[0] in "+-" else "+" + tail)
    if isinstance(value, list):
        return "[" + ",".join(compact(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(json.dumps(k, ensure_ascii=False) + ":" + compact(v) for k, v in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False)


def number_expansion(text):
    """The bytes that a number takes beyond its text once it is written out. `None` if it can't be counted."""
    mantissa, e, exponent = text.lower().partition("e")
    if not e:
        return 0
    exponent = int(exponent)
    if not SMALLEST <= exponent <= LARGEST:
        return None
    negative = mantissa.startswith("-")
    whole, _, part = mantissa.removeprefix("-").partition(".")
    scale = max(len(part) - exponent, 0)
    digits = whole + part
    zeros = len(digits) - len(digits.lstrip("0"))
    if zeros == len(digits):
        sign, before = 0, 1
    else:
        sign, before = int(negative), max(len(whole) - 1 - zeros + exponent + 1, 1)
    after = scale + 1 if scale else 0
    return max(sign + before + after - len(text), 0)


def measure(value):
    """Depth, nodes and full size, or `None`. The names of fields are no nodes, but they count in the size."""
    deepest, nodes, extra, todo = 0, 0, 0, [(value, 0)]
    while todo:
        item, depth = todo.pop()
        deepest, nodes = max(deepest, depth), nodes + 1
        if isinstance(item, Written):
            more = number_expansion(compact(item))
            if more is None:
                return None
            extra += more
        elif isinstance(item, (list, dict)):
            todo += [(inner, depth + 1) for inner in (item.values() if isinstance(item, dict) else item)]
    full = len(compact(value).encode()) + extra
    return (deepest, nodes, full) if full <= MOST else None


def nested(count):
    value = []
    for _ in range(count - 1):
        value = [value]
    return value


EXAMPLES = [
    # resources/src/mcp/schema_check/tests.rs 280 to 304.
    ({"d": "x" * 92}, (1, 2, 100)), (read("[1e100]"), (1, 2, 103)), (read("[-1e-400]"), (1, 2, 405)),
    (read("[0.001e-10]"), (1, 2, 17)), (read("[0e-10]"), (1, 2, 14)), (read("[-0e-10]"), (1, 2, 14)),
    (read("[1.50e2]"), (1, 2, 9)), (read("[0e1000]"), (1, 2, 9)),
    # The same file, 274: no such exponent can be counted.
    (read("1e99999999999999999999"), None),
    # The same file, 310: 20,000 values in a list are one node too many.
    ([None] * 20_000, (1, 20_001, 100_001)), ([None] * 19_999, (1, 20_000, 99_996)),
    # The innermost of 33 lists is 32 deep, and that still fits. It is 66 bytes long. With 34 it does not.
    (nested(33), (32, 33, 66)), (nested(34), (33, 34, 68)),
    # A stored `null` is a value and not the absence of one.
    (None, (0, 1, 4)), (read("1e70000"), (0, 1, 70_001)), ({}, (0, 1, 2)),
]  # fmt: skip


def main():
    if len(sys.argv) > 1:
        print(measure(read(Path(sys.argv[1]).read_text())))
        return 0
    wrong = [(compact(value)[:40], wanted, measure(value)) for value, wanted in EXAMPLES if measure(value) != wanted]
    for text, wanted, found in wrong:
        print(f"{text}: {found}, and not {wanted}")
    print(f"{len(EXAMPLES) - len(wrong)} of {len(EXAMPLES)} examples as expected")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
