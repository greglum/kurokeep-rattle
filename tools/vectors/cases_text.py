"""Mappings for the text crates: base64, hex, json and utf8."""

from __future__ import annotations

from typing import Any, Iterator

from core import Case, Steps, check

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


def reprint(answers: list[str]) -> Steps:
    """A canonical print is a fixed point: parsing and printing it gives the same bytes."""
    printed = answers[0]
    yield [check(printed, "json-parse-print", printed)]


def json_texts(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        parse = check("", "json-parse-print", c["input"], how="accepted")
        if c["id"].startswith("i_"):
            yield Case(c["id"], [parse], informational=True)
        elif c["expect"] == "accept":
            yield Case(c["id"], [parse], follow=reprint)
        elif c["expect"] == "reject":
            yield Case(c["id"], [check("none", "json-parse-print", c["input"])])
        else:
            raise ValueError(f"{c['id']}: unexpected expect {c['expect']!r}")


def utf8_of_json_suite(doc: dict[str, Any]) -> Iterator[Case]:
    inputs = {c["id"]: c["input"] for c in doc["cases"]}
    for name in ILL_FORMED_UTF8:
        yield Case(name, [check("bad", "utf8-validate", inputs[name])])
