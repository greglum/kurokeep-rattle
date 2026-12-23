"""Every request that `vecrun` knows needs handwritten probes: one that expects an exact value and,
where the function behind it can refuse, one that expects an exact refusal. So a new handler cannot
be added without them."""

from __future__ import annotations

from typing import Callable

from core import REFUSED
from probes import probes


def uncovered(ask: Callable[[list[str]], list[str | None]]) -> list[str]:
    """What the handwritten probes lack for the requests that `list-ops` names."""
    [answer] = ask(["list-ops"])
    if answer is None or " " not in answer:
        return [f"list-ops did not answer a list: {answer!r}"]
    ops = {}
    for item in answer.split(" "):
        name, flag = item.rsplit(":", 1)
        if flag not in ("r", "-") or name in ops:
            return [f"list-ops: bad or repeated entry {item!r}"]
        ops[name] = flag == "r"

    accepting: set[str] = set()
    refusing: set[str] = set()
    for case in probes():
        if case.skip is not None or case.informational:
            continue
        for check in case.checks:
            if check.how != "equal":
                continue
            op = check.request.split(" ", 1)[0]
            (refusing if check.expected.startswith(REFUSED) else accepting).add(op)

    missing = [f"{op}: no probe that expects a value" for op in ops if op not in accepting]
    missing += [
        f"{op}: no probe that expects a refusal"
        for op, refuses in ops.items()
        if refuses and op not in refusing
    ]
    missing += [
        f"{op}: a probe for a request that list-ops does not name"
        for op in sorted((accepting | refusing) - set(ops))
    ]
    return missing
