"""Probes of base64, hex, utf8 and json. The expected prints of JSON are written out by hand."""

from __future__ import annotations

from typing import Iterator

from core import Case
from probes_common import gives, refuses


def text(value: str) -> str:
    return value.encode().hex()


def base64_probes() -> Iterator[Case]:
    yield gives("base64-encode", text("Zm9vYmE="), "base64-encode", text("fooba"))
    yield gives("base64-decode", text("fooba"), "base64-decode", text("Zm9vYmE="))
    for name, encoded in (
        ("no padding", "Zm9vYmE"),
        ("padding cut short", "Zg="),
        ("padding in the middle", "Zg==Zg=="),
        ("the URL-safe alphabet", "-_8="),
        ("a space", "Zm9v Yg="),
        ("nonzero unused bits, one byte", "Zh=="),
        ("nonzero unused bits, two bytes", "Zm9="),
    ):
        yield refuses(f"base64 refuses {name}", "not-base64", "base64-decode", text(encoded))

    # RFC 4648 section 5: 62 is `-` and 63 is `_`; section 3.2 lets padding be left out.
    for name, value, encoded in (
        ("empty", "", ""),
        ("one byte", "66", "Zg"),
        ("two bytes", "666f", "Zm8"),
        ("letters 62 and 63", "fbff", "-_8"),
    ):
        yield gives(f"base64url-encode, {name}", text(encoded), "base64url-encode", value)
        yield gives(f"base64url-decode, {name}", value, "base64url-decode", text(encoded))
    for name, encoded in (
        ("padding", "Zg=="),
        ("standard alphabet", "+/8"),
        ("one leftover letter", "Zm9vY"),
        ("nonzero unused bits", "Zh"),
    ):
        yield refuses(f"base64url refuses {name}", "not-base64url", "base64url-decode",
                      text(encoded))


def hex_probes() -> Iterator[Case]:
    yield gives("hex-encode", text("00ff1a"), "hex-encode", "00ff1a")
    yield gives("hex-decode", "00ff1a", "hex-decode", text("00ff1a"))
    for name, encoded in (
        ("uppercase", "0A"),
        ("an odd length", "abc"),
        ("another letter", "0g"),
    ):
        yield refuses(f"hex refuses {name}", "not-hex", "hex-decode", text(encoded))


def utf8_probes() -> Iterator[Case]:
    for name, value in (
        ("empty", ""),
        ("ASCII", text("plain")),
        ("U+007F", "7f"),
        ("U+0080", "c280"),
        ("U+07FF", "dfbf"),
        ("U+0800", "e0a080"),
        ("U+FFFF", "efbfbf"),
        ("U+10000", "f0908080"),
        ("U+10FFFF", "f48fbfbf"),
        ("2, 3 and 4 bytes in a row", "c3a9e282acf09d849e"),
    ):
        yield gives(f"utf8, {name}", "ok", "utf8-validate", value)
    for name, value in (
        ("an overlong U+007F", "c1bf"),
        ("a surrogate, U+D800", "eda080"),
        ("U+110000", "f4908080"),
        ("a continuation byte alone", "80"),
        ("a sequence cut short", "e282"),
    ):
        yield refuses(f"utf8 refuses {name}", "not-utf8", "utf8-validate", value)


# Each input with the print that it must give.
PRINTS = (
    ("null", "null", "null"),
    ("true between spaces", " \t\r\ntrue ", "true"),
    ("false", "false", "false"),
    ("minus zero", "-0", "-0"),
    ("a capital exponent", "1E+10", "1E+10"),
    ("a fraction with an exponent", "-0.50e-3", "-0.50e-3"),
    ("a long integer", "123456789012345678901234567890", "123456789012345678901234567890"),
    ("an empty string", '""', '""'),
    ("an escaped slash", '"a\\/b"', '"a/b"'),
    ("an escaped letter", '"\\u0041"', '"A"'),
    ("an escaped control, lowercase", '"\\u001F"', '"\\u001f"'),
    ("the short escapes", '"\\b\\f\\n\\r\\t\\"\\\\"', '"\\b\\f\\n\\r\\t\\"\\\\"'),
    ("a long escape of a short one", '"\\u000A"', '"\\n"'),
    ("an escaped e acute", '"\\u00e9"', '"é"'),
    ("a surrogate pair", '"\\uD834\\uDD1E"', '"\U0001d11e"'),
    ("an escaped delete", '"\\u007f"', '"\x7f"'),
    ("an empty array", "[ ]", "[]"),
    ("an empty object", "{ }", "{}"),
    ("nested containers", " [ 1 , [ ] , { \"a\" : [ { } ] } ] ", '[1,[],{"a":[{}]}]'),
    (
        "member order and a repeated key",
        '{ "b" : 1 , "a" : [ true , null ] , "b" : 2 }',
        '{"b":1,"a":[true,null],"b":2}',
    ),
    ("128 arrays", "[" * 128 + "]" * 128, "[" * 128 + "]" * 128),
)


def json_probes() -> Iterator[Case]:
    for name, source, printed in PRINTS:
        yield gives(f"json, {name}", text(printed), "json-parse-print", text(source))
    yield refuses("json refuses a trailing comma", "invalid-syntax", "json-parse-print",
                  text("[1,]"))
    yield refuses("json refuses 129 arrays", "depth-limit", "json-parse-print",
                  text("[" * 129 + "]" * 129))
    yield refuses("json refuses more than 1 MiB", "size-limit", "json-parse-print",
                  text(" " * (1024 * 1024 - 3) + "null"))


def text_probes() -> Iterator[Case]:
    yield from base64_probes()
    yield from hex_probes()
    yield from utf8_probes()
    yield from json_probes()
