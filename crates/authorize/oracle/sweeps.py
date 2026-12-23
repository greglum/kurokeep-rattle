"""What the earlier gateway answers in every state that `src/tests/every.rt` goes through.

    python3 sweeps.py           prints the checksum and the counts of each sweep
    python3 sweeps.py --check   compares them with the numbers in `src/tests/every.rt`, and fails if one differs

The rules are in `reference.py`, which is a translation of that gateway's SQL and Rust checks. Only the standard library
is needed. The rows are made here from the number of a state, and in the tests once more from the same number. This
program never reads what the Rattle crate answers: `--check` reads the expected numbers in the test file and no more.
"""

import re
import sys
from functools import lru_cache
from pathlib import Path

import reference as ref
from reference import put

NOW, KEY, PERSON, OTHER = 1790000000, 1, 20, 21
EARLIEST, LATEST = -(2**63), 2**63 - 1
OPERATIONS = [
    "sql.query", "vector.search", "search.query", "model.generate", "model.embed", "model.decide", "mcp.call",
]  # fmt: skip
CHAT = "model.generate"
# The order of the counts: `Allow`, then the answers in the order of the type `Answer`.
ANSWERS = [
    "Allow", "NotFound", "InvalidApiKey", "ApiKeyRevoked", "ApiKeyExpired", "PrincipalDisabled", "AppDisabled",
    "OriginMismatch", "Unauthenticated", "Forbidden", "ForbiddenScope", "ForbiddenAppGrant", "ForbiddenUserGrant",
    "ForbiddenResource", "AppRefused", "UnknownTool",
]  # fmt: skip
MISSING, FOREIGN, DISABLED, ENABLED = range(4)


class Tally:
    def __init__(self):
        self.sum, self.counts = 0, [0] * len(ANSWERS)

    def number(self, value):
        self.sum = (self.sum * 31 + value + 1) % 2**64

    def text(self, words):
        for byte in words.encode():
            self.number(byte)

    def answer(self, name):
        self.counts[ANSWERS.index(name)] += 1
        if name == "Allow":
            self.number(0)
        return name == "Allow"

    def gateway(self, name, operation):
        if self.answer(name):
            return
        status, code, message = ref.gateway_wire(name, operation)
        self.number(status)
        self.text(code)
        self.text(message)

    def mcp(self, name, operation):
        """Both ways to speak, one after the other. The code of an error is below zero, and counts without its sign."""
        if self.answer(name):
            return
        for modern in (False, True):
            status, rpc, data, message = ref.mcp_wire(modern, name, operation)
            self.number(status)
            self.number(-rpc if rpc else 0)
            if rpc:
                self.text(data or "")
                self.text(message)

    def session(self, name):
        if self.answer(name):
            return
        status, code, hint = ref.session_wire(name)
        self.number(status)
        self.text(code)
        self.number(hint)


def digits(n, *bases):
    out = []
    for base in bases:
        n, digit = divmod(n, base)
        out.append(digit)
    assert n == 0
    return out


# ---- Rows


def person_and_app(person, app):
    """The rows of a principal and an app. A row of someone else is there in every state."""
    ref.empty()
    put("principals", (OTHER, None))
    put("apps", ("shop", 1))
    if person >= DISABLED:
        put("principals", (PERSON, 1 if person == DISABLED else None))
    if app >= DISABLED:
        put("apps", ("desk", app == ENABLED))


def around(user_app, crew_app, in_crew):
    """Who may open the app, with rows of other apps, groups and people beside it."""
    put("user_app_access", (OTHER, "desk"), (PERSON, "shop"))
    put("group_members", ("crew", OTHER), ("night", PERSON))
    put("group_app_access", ("night", "shop"))
    if user_app:
        put("user_app_access", (PERSON, "desk"))
    if crew_app:
        put("group_app_access", ("crew", "desk"))
    if in_crew:
        put("group_members", ("crew", PERSON))


def resource_grants(operation, app, app_else, person, guild, in_guild, crew):
    """`guild` and `crew` are two groups with the same grant on the resource. `*_else` is for the next operation."""
    another = OPERATIONS[(OPERATIONS.index(operation) + 1) % 7]
    put("app_resource_grants", ("shop", "model", operation), ("desk", "spare", operation))
    put("user_resource_grants", (PERSON, "model", another), (OTHER, "model", operation), (PERSON, "spare", operation))
    put("group_resource_grants", ("night", "model", another), ("night", "spare", operation))
    if app:
        put("app_resource_grants", ("desk", "model", operation))
    if app_else:
        put("app_resource_grants", ("desk", "model", another))
    if person:
        put("user_resource_grants", (PERSON, "model", operation))
    if guild:
        put("group_resource_grants", ("guild", "model", operation))
    if in_guild:
        put("group_members", ("guild", PERSON))
    if crew:
        put("group_resource_grants", ("crew", "model", operation))


def resource_row(state):
    """0 is no row, 1 to 3 is a disabled one of each kind, and 4 to 6 an enabled one."""
    put("resources", ("spare", 1, "model"))
    if state:
        put("resources", ("model", state > 3, ["sql", "vector", "model"][(state - 1) % 3]))


def tool_rows(app, app_else, person, crew, row):
    put("app_mcp_tool_grants", ("shop", "files", "read"), ("desk", "spare", "read"))
    put("user_mcp_tool_grants", (PERSON, "files", "write"), (OTHER, "files", "read"), (PERSON, "spare", "read"))
    put("group_mcp_tool_grants", ("night", "files", "write"))
    if app:
        put("app_mcp_tool_grants", ("desk", "files", "read"))
    if app_else:
        put("app_mcp_tool_grants", ("desk", "files", "write"))
    if person:
        put("user_mcp_tool_grants", (PERSON, "files", "read"))
    if crew:
        put("group_mcp_tool_grants", ("crew", "files", "read"))
    enabled, approved, removed, was, schema, notes = digits((row or 1) - 1, 2, 2, 2, 3, 2, 3)
    put("mcp_upstreams", ("files", enabled), ("spare", 1))
    good = (2, None, "new", 1, "new", 0)
    put("mcp_upstream_tools", ("files", "write", *good), ("spare", "read", *good))
    if row:
        sizes = (65536 + schema, [None, 8192, 8193][notes])
        hash_then = [None, "old", "new"][was]
        put("mcp_upstream_tools", ("files", "read", *sizes, "new", approved, hash_then, removed))


def key_row(revoked, expiry):
    end = [None, EARLIEST, NOW - 1, NOW, NOW + 1, LATEST][expiry]
    put("api_keys", (KEY, "prefix", "secret", "desk", PERSON, 1 if revoked else None, end))


# ---- Decisions that many states share


@lru_cache(maxsize=None)
def on_resource(grants, state, operation):
    """Bits 0 to 8 of `grants`: `around`, then `resource_grants`. Whether the app opens, and the decision."""
    bits = digits(grants, *[2] * 9)
    person_and_app(ENABLED, ENABLED)
    around(*bits[:3])
    resource_grants(operation, *bits[3:])
    resource_row(state)
    return ref.app_access(PERSON, "desk"), ref.resource_decision(PERSON, "desk", "model", operation)


@lru_cache(maxsize=None)
def on_tool(grants, row):
    bits = digits(grants, *[2] * 7)
    person_and_app(ENABLED, ENABLED)
    around(*bits[:3])
    tool_rows(*bits[3:], row)
    key_row(0, 0)
    return ref.app_access(PERSON, "desk"), ref.tool_found(PERSON, "desk", "files", "read", KEY, NOW)


@lru_cache(maxsize=None)
def of_key(key, origin, person, app, revoked, expiry):
    """`key`: no row, a secret that does not fit, or the right one."""
    person_and_app(person, app)
    if key:
        key_row(revoked, expiry)
    at = ["management", ("app", "desk"), ("app", "shop"), "preview"][origin]
    return ref.key_layer(at, "prefix", "secret" if key == 2 else "another", NOW)


# ---- The sweeps


def every_state_of_a_key():
    """Key, origin, person, app, revoked, expiry, scope, and the grants: none, the app alone, or all."""
    chat, chat_mcp, tool = Tally(), Tally(), Tally()
    for n in range(3 * 4 * 4 * 4 * 2 * 6 * 2 * 3):
        *key, scoped, grants = digits(n, 3, 4, 4, 4, 2, 6, 2, 3)
        refused = of_key(*key)
        may_open, decision = on_resource([0, 1, 0b101001][grants], 6, CHAT)
        _, found = on_tool([0, 1, 0b101001][grants], 1 + sum([1, 2, 0, 16, 0, 0]))
        chat.gateway(refused or ref.gateway_use(scoped, CHAT, decision), CHAT)
        chat_mcp.mcp(refused or ref.mcp_use(may_open, scoped, CHAT, decision), CHAT)
        tool.mcp(refused or ref.mcp_tool(may_open, scoped, found), "mcp.call")
    return chat, chat_mcp, tool


def every_use_of_a_resource():
    """Nine bits of grants, seven states of the row, seven operations, and the scope."""
    gateway, mcp = Tally(), Tally()
    for n in range(512 * 7 * 7 * 2):
        grants, state, index, scoped = digits(n, 512, 7, 7, 2)
        operation = OPERATIONS[index]
        may_open, decision = on_resource(grants, state, operation)
        gateway.gateway(ref.gateway_use(scoped, operation, decision), operation)
        mcp.mcp(ref.mcp_use(may_open, scoped, operation, decision), operation)
    return gateway, mcp


def every_use_in_a_session():
    """The same without the scope."""
    tally = Tally()
    for n in range(512 * 7 * 7):
        grants, state, index = digits(n, 512, 7, 7)
        tally.session(on_resource(grants, state, OPERATIONS[index])[1])
    return (tally,)


def every_state_of_a_session():
    """The person, the app, three grants, and the row of the model: none, disabled or enabled."""
    tally = Tally()
    for n in range(4 * 4 * 2 * 2 * 2 * 3):
        person, app, opens, granted, may, state = digits(n, 4, 4, 2, 2, 2, 3)
        person_and_app(person, app)
        around(opens, 0, 0)
        resource_grants(CHAT, granted, 0, may, 0, 0, 0)
        resource_row([0, 3, 6][state])
        in_session = ref.signed_in(PERSON)
        tally.session(ref.resource_decision(PERSON, "desk", "model", CHAT) if in_session else "Unauthenticated")
    return (tally,)


def every_call_of_a_tool():
    """Seven bits of grants, 145 states of the row, and the scope."""
    tally = Tally()
    for n in range(128 * 145 * 2):
        grants, row, scoped = digits(n, 128, 145, 2)
        may_open, found = on_tool(grants, row)
        tally.mcp(ref.mcp_tool(may_open, scoped, found), "mcp.call")
    return (tally,)


def every_way_into_an_app():
    """Three bits of access, the person, and the app. The earlier gateway asks only after the session or the key was
    checked, and so after the check on the person."""
    tally = Tally()
    for n in range(8 * 4 * 4):
        access, person, app = digits(n, 8, 4, 4)
        person_and_app(person, app)
        around(*digits(access, 2, 2, 2))
        opens = ref.signed_in(PERSON) and ref.app_access(PERSON, "desk")
        tally.number(opens)
        tally.counts[0 if opens else ANSWERS.index("Forbidden")] += 1
    return (tally,)


SWEEPS = [
    every_state_of_a_key, every_use_of_a_resource, every_use_in_a_session, every_state_of_a_session,
    every_call_of_a_tool, every_way_into_an_app,
]  # fmt: skip


def expected(source, name):
    """The numbers in the body of the test with this name."""
    body = source[source.index(f"fn {name}()"):]
    body = body[: body.index("\n}\n")]
    found = re.findall(r"is_as_expected\(\s*&\w+,\s*(\d+),\s*\[([\d,\s]+)\]\s*\)", body)
    return [(int(total), [int(x) for x in counts.split(",") if x.strip()]) for total, counts in found]


def main():
    check, wrong = "--check" in sys.argv[1:], 0
    source = (Path(__file__).parent.parent / "src/tests/every.rt").read_text() if check else ""
    for sweep in SWEEPS:
        tallies = [(tally.sum, tally.counts) for tally in sweep()]
        if check:
            same = expected(source, sweep.__name__) == tallies
            wrong += not same
            print(f"{sweep.__name__}: {'as in the tests' if same else 'NOT as in the tests'}")
            continue
        for total, counts in tallies:
            words = ", ".join(f"{word} {count}" for word, count in zip(ANSWERS, counts) if count)
            print(f"{sweep.__name__}: {sum(counts)} states\n  {words}\n  {total}, {counts}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
