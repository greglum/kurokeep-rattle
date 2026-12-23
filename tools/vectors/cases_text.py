"""Mappings for the text crates: base64, hex, json and utf8."""

from __future__ import annotations

from typing import Any, Iterator

from core import Case, check, refused
from json_canon import canonical

# The cases of the JSON test suite whose input is not well-formed UTF-8 (RFC 3629).
ILL_FORMED_UTF8 = (
    "n_array_a_invalid_utf8",
    "n_array_invalid_utf8",
    "n_number_invalid-utf-8-in-bigger-int",
    "n_number_invalid-utf-8-in-exponent",
    "n_number_invalid-utf-8-in-int",
    "n_number_real_with_invalid_utf8_after_e",
    "n_object_lone_continuation_byte_in_key_and_trailing_comma",
    "n_string_invalid-utf-8-in-escape",
    "n_string_invalid_utf8_after_escape",
    "n_structure_incomplete_UTF8_BOM",
    "n_structure_lone-invalid-utf-8",
    "n_structure_single_eacute",
)

# The two refused texts that nest 100,000 deep: the depth limit of 128 is what stops them. Every
# other refused text must be refused by the grammar.
TOO_DEEP = ("n_structure_100000_opening_arrays", "n_structure_open_array_object")

SELF_CONSISTENCY = "no canonical print worked out here: only checked to be a fixed point"


def base64_text(doc: dict[str, Any]) -> Iterator[Case]:
    """`expect` holds the ASCII bytes of the published text."""
    for c in doc["cases"]:
        yield Case(
            c["id"],
            [
                check(c["expect"], "base64-encode", c["input"]),
                check(c["input"], "base64-decode", c["expect"]),
            ],
        )


def base16_text(doc: dict[str, Any]) -> Iterator[Case]:
    """The published text is uppercase and the hex crate is lowercase, so lowercase it first."""
    for c in doc["cases"]:
        text = bytes.fromhex(c["expect"]).lower().hex()
        yield Case(
            c["id"],
            [check(text, "hex-encode", c["input"]), check(c["input"], "hex-decode", text)],
            note="published uppercase text compared in lowercase",
        )


def accepted_text(case_id: str, text: str) -> Case:
    """An accepted text must give the canonical print that this tool works out, and that print must
    give itself. Without one, the print must at least give itself."""
    expected = canonical(bytes.fromhex(text))
    if expected is None:

        def reprint(answers: list[str]) -> Any:
            yield [check(answers[0], "json-parse-print", answers[0])]

        first = check("", "json-parse-print", text, how="accepted")
        return Case(case_id, [first], follow=reprint, note=SELF_CONSISTENCY)
    printed = expected.hex()
    return Case(
        case_id,
        [
            check(printed, "json-parse-print", text),
            check(printed, "json-parse-print", printed),
        ],
    )


def json_texts(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        if c["id"].startswith("i_"):
            parse = check("", "json-parse-print", c["input"], how="accepted")
            yield Case(c["id"], [parse], informational=True)
        elif c["expect"] == "accept":
            yield accepted_text(c["id"], c["input"])
        elif c["expect"] == "reject":
            reason = "depth-limit" if c["id"] in TOO_DEEP else "invalid-syntax"
            yield Case(c["id"], [refused(reason, "json-parse-print", c["input"])])
        else:
            raise ValueError(f"{c['id']}: unexpected expect {c['expect']!r}")


def utf8_of_json_suite(ill_formed: tuple[str, ...]) -> Any:
    """An accepted JSON text is UTF-8 (RFC 8259, section 8.1), and the named refused ones are not."""

    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        inputs = {c["id"]: c["input"] for c in doc["cases"]}
        for name in ill_formed:
            yield Case(name, [refused("not-utf8", "utf8-validate", inputs[name])])
        for c in doc["cases"]:
            if c["expect"] == "accept" and not c["id"].startswith("i_"):
                yield Case(c["id"], [check("ok", "utf8-validate", c["input"])])

    return cases
