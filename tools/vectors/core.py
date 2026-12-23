"""What a case is: request lines, what their answers must look like, and later requests that are
built from earlier answers."""

from __future__ import annotations

import dataclasses
from typing import Any, Callable, Generator, Iterator

# Yields one batch of checks at a time and is sent the answers to that batch.
Steps = Generator[list["Check"], list[str], None]

REFUSED = "refused "
PROTOCOL_ERROR = "protocol-error"


@dataclasses.dataclass
class Check:
    """One request line and what its answer must be.

    `how` is `equal`, `not-equal`, `prefix` (the answer starts with `expected`), `not-prefix`,
    `accepted` (any answer but a refusal) or `refused-any` (any refusal). A vector that gives a
    reason expects a refusal by `equal` with the exact `refused <reason>`, and `why` then says why
    the case expects it. `refused-any` is for a suite that only says no; the run counts the reasons
    it got. A `protocol-error` answer and a missing answer fail every check.
    """

    request: str
    expected: str = ""
    how: str = "equal"
    why: str | None = None

    def holds(self, answer: str | None) -> bool:
        if answer is None or answer.startswith(PROTOCOL_ERROR):
            return False
        if self.how == "equal":
            return answer == self.expected
        if self.how == "refused-any":
            return answer.startswith(REFUSED)
        if answer.startswith(REFUSED):
            return False
        if self.how == "accepted":
            return True
        if self.how == "prefix":
            return answer.startswith(self.expected)
        if self.how == "not-prefix":
            return not answer.startswith(self.expected)
        if self.how == "not-equal":
            return answer != self.expected
        raise ValueError(f"unknown kind of check {self.how!r}")

    @property
    def refusal(self) -> str | None:
        """The label under which an expected refusal is counted, or None for another check."""
        if self.how != "equal" or not self.expected.startswith(REFUSED):
            return None
        return f"{self.expected} ({self.why})" if self.why else self.expected

    def describe(self) -> str:
        return {
            "equal": self.expected,
            "not-equal": f"an answer other than {self.expected}, and no refusal",
            "prefix": f"an answer starting with {self.expected}",
            "not-prefix": f"an answer not starting with {self.expected}, and no refusal",
            "accepted": "any answer but a refusal",
            "refused-any": "any refusal",
        }[self.how]


class Mismatch(Exception):
    """Something that the driver compares itself, without a request, did not match."""

    def __init__(self, what: str, expected: str, actual: str) -> None:
        super().__init__(what)
        self.what, self.expected, self.actual = what, expected, actual


def must_equal(what: str, expected: str, actual: str) -> None:
    if expected != actual:
        raise Mismatch(what, expected, actual)


@dataclasses.dataclass
class Case:
    """A vector case passes when all its checks hold, those of `follow` included.

    `follow` is called with the answers to `checks`, once they all hold. It yields further batches.
    An informational case fails only on a `protocol-error` or a missing answer. `known` names the
    finding of a case whose check expects an answer that the vector does not accept.
    """

    id: str
    checks: list[Check] = dataclasses.field(default_factory=list)
    skip: str | None = None
    informational: bool = False
    note: str | None = None
    follow: Callable[[list[str]], Steps] | None = None
    known: str | None = None

    def steps(self) -> Steps:
        answers = yield self.checks
        if self.follow is not None:
            yield from self.follow(answers)


def field(hex_text: str) -> str:
    """A byte string as the protocol writes it."""
    return hex_text or "-"


def line(op: str, *fields: object) -> str:
    return " ".join([op, *(field(str(value)) for value in fields)])


def check(expected: str, op: str, *fields: object, how: str = "equal") -> Check:
    return Check(line(op, *fields), field(expected), how)


def refused(reason: str, op: str, *fields: object, why: str | None = None) -> Check:
    return Check(line(op, *fields), REFUSED + reason, why=why)


def accepted(op: str, *fields: object) -> Check:
    """For a value that a later check uses."""
    return Check(line(op, *fields), how="accepted")


def wycheproof_tests(doc: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    tests = [(group, test) for group in doc["testGroups"] for test in group["tests"]]
    if len(tests) != doc["numberOfTests"]:
        raise ValueError(f"{len(tests)} tests, but numberOfTests is {doc['numberOfTests']}")
    yield from tests


def unhex(answer: str) -> bytes:
    """The bytes of an answer."""
    return b"" if answer == "-" else bytes.fromhex(answer)
