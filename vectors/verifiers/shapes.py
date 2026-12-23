"""Schema and hex-input checks for protocol shape-list vector files."""

from __future__ import annotations

from typing import Any

from .common import check_uniform_schema, from_hex

# Shape-list files whose accept/reject rules are protocol-level specifications
# rather than recomputable cryptographic functions. They are schema-checked and
# explicitly reported as "not machine-verified" (never silently skipped).
NOT_MACHINE_VERIFIED = {
    "http1/chunk-lines.json",
    "http1/chunked.json",
    "http1/request-targets.json",
    "http1/requests.json",
    "http1/responses.json",
    "http1/smuggling.json",
    "http1/trailers.json",
    "json/rfc8259.json",
    "json/jsontestsuite.json",
}


def verify_shape_list(rel: str, doc: dict[str, Any]) -> int:
    check_uniform_schema(rel, doc)
    # Also validate every hex input field in shape lists
    for c in doc["cases"]:
        for hk in ("wire", "request", "input"):
            if hk in c:
                from_hex(c[hk])
    return len(doc["cases"])
