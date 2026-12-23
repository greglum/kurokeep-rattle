"""What a case is: request lines, what their answers must look like, and later requests that are
built from earlier answers."""

from __future__ import annotations

import dataclasses
from typing import Any, Callable, Generator, Iterator

# Yields one batch of checks at a time and is sent the answers to that batch.
Steps = Generator[list["Check"], list[str], None]


@dataclasses.dataclass
class Check:
    """One request line and what its answer must be.

    `how` is `equal`, `not-equal`, `prefix` (the answer starts with `expected`), `not-prefix`,
    `accepted` (any answer but `none`) or `error`. An `error` answer passes only `error`.
    """

    request: str
    expected: str = ""
    how: str = "equal"

    def holds(self, answer: str | None) -> bool:
        if answer is None:
            return False
        if answer.startswith("error") or self.how == "error":
            return self.how == "error" and answer.startswith("error ")
        if self.how == "accepted":
            return answer != "none"
        if self.how == "prefix":
            return answer.startswith(self.expected)
        if self.how == "not-prefix":
            return not answer.startswith(self.expected)
        if self.how == "not-equal":
            return answer != self.expected
        return answer == self.expected

    def describe(self) -> str:
        return {
            "equal": self.expected,
            "not-equal": f"anything but {self.expected}",
            "prefix": f"an answer starting with {self.expected}",
            "not-prefix": f"an answer not starting with {self.expected}",
            "accepted": "any answer but none",
            "error": "an error answer",
        }[self.how]


@dataclasses.dataclass
class Case:
    """A vector case passes when all its checks hold, those of `follow` included.

    `follow` is called with the answers to `checks`, once they all hold. It yields further batches.
    """

    id: str
    checks: list[Check] = dataclasses.field(default_factory=list)
    skip: str | None = None
    informational: bool = False
    note: str | None = None
    follow: Callable[[list[str]], Steps] | None = None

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
