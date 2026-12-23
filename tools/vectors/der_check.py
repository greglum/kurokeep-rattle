"""This tool's own strict DER reading of a SEQUENCE of two INTEGERs from 0 up (X.690, sections 8 and
10), written apart from crates/der, to say what the crate's reader must do with each signature."""

from __future__ import annotations


def element(data: bytes, tag: int) -> tuple[bytes, bytes] | None:
    """The content of the element with this tag at the start of `data`, and what follows it. The
    length must be in its shortest definite form."""
    if len(data) < 2 or data[0] != tag:
        return None
    first, start = data[1], 2
    if first < 0x80:
        length = first
    else:
        count = first & 0x7F
        if count == 0 or len(data) < 2 + count or data[2] == 0:
            return None
        length = int.from_bytes(data[2 : 2 + count], "big")
        if length < 0x80:
            return None
        start += count
    if len(data) - start < length:
        return None
    return data[start : start + length], data[start + length :]


def magnitude(content: bytes) -> bytes | None:
    """The bytes of a non-negative INTEGER without its sign byte. None for an empty, negative or
    padded one."""
    if not content or content[0] >= 0x80:
        return None
    if content[0] == 0:
        if len(content) > 1 and content[1] < 0x80:
            return None
        return content[1:]
    return content


def two_integers(data: bytes) -> tuple[bytes, bytes] | None:
    outer = element(data, 0x30)
    if outer is None or outer[1]:
        return None
    first = element(outer[0], 2)
    if first is None:
        return None
    second = element(first[1], 2)
    if second is None or second[1]:
        return None
    numbers = magnitude(first[0]), magnitude(second[0])
    if numbers[0] is None or numbers[1] is None:
        return None
    return numbers
