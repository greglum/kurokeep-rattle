"""The static list of areas and the `@case` decorator that registers every test method."""

import importlib
import re
from dataclasses import dataclass

# (code, module under suite.areas, title). Order is the run order and the order in CASES.md.
AREAS = (
    ("GW-CHAT", "chat", "OpenAI chat completions"),
    ("GW-RESP", "responses", "OpenAI responses"),
    ("GW-EMB", "embeddings", "Embeddings"),
    ("GW-MODELS", "models", "Models list"),
    ("GW-ANTH", "anthropic", "Anthropic messages"),
    ("AUTH", "auth", "Key auth, scopes and sign-in"),
    ("GRANT", "grants", "Grants"),
    ("LIMIT", "limits", "Rate limits"),
    ("SPEND", "spend", "Monthly spend ceilings"),
    ("LEDGER", "ledger", "Ledger holds and settlement"),
    ("ROUTE", "routing", "Routing and failover"),
    ("GUARD", "guardrails", "Guardrails"),
    ("PROMPT", "prompts", "Prompts"),
    ("THREAD", "threads", "Threads"),
    ("MCP", "mcp", "MCP"),
    ("ADMIN", "admin", "Admin API"),
    ("REL", "releases", "Release hosting"),
    ("HTTP", "hygiene", "HTTP hygiene"),
)
CASES = {}
_ID = re.compile(r"^([A-Z]+(?:-[A-Z]+)?)-(\d{3})$")
_METHOD = re.compile(r"^test_(\d{3})_[a-z0-9_]+$")


@dataclass(frozen=True)
class CaseInfo:
    id: str
    area: str
    asserts: str
    source: str
    provisional: str  # why the expectation is uncertain, or "" when source settles it
    test: str  # unittest name: module.Class.method


def case(case_id, asserts, source, provisional=""):
    """Register a test method. Its name must carry the same number as its id."""
    found = _ID.match(case_id)
    if not found or found.group(1) not in {a[0] for a in AREAS}:
        raise ValueError(f"bad case id {case_id}")

    def wrap(method):
        named = _METHOD.match(method.__name__)
        if not named or named.group(1) != found.group(2):
            raise ValueError(f"{case_id}: method {method.__name__} must start with test_{found.group(2)}_")
        if case_id in CASES:
            raise ValueError(f"duplicate case id {case_id}")
        test = f"{method.__module__}.{method.__qualname__}"
        CASES[case_id] = CaseInfo(case_id, found.group(1), asserts, source, provisional, test)
        method.case_id = case_id
        return method

    return wrap


def load():
    """Import every area. An area that does not import, or registers nothing, is an error."""
    for code, module, _ in AREAS:
        importlib.import_module(f"suite.areas.{module}")
        if not any(c.area == code for c in CASES.values()):
            raise RuntimeError(f"area {code} registered no cases")
    order = {a[0]: i for i, a in enumerate(AREAS)}
    return sorted(CASES.values(), key=lambda c: (order[c.area], c.id))
