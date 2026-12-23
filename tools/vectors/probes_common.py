"""One probe is one request with its exact answer."""

from __future__ import annotations

from core import Case, check, refused


def gives(name: str, expected: str, op: str, *fields: object) -> Case:
    return Case(name, [check(expected, op, *fields)])


def refuses(name: str, reason: str, op: str, *fields: object) -> Case:
    return Case(name, [refused(reason, op, *fields)])
