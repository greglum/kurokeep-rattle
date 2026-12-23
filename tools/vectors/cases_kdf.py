"""Mappings for the `kdf` crate: HMAC, HKDF, PBKDF2 and SCRAM-SHA-256."""

from __future__ import annotations

from typing import Any, Callable, Iterator

from core import Case, Check, Steps, accepted, check, must_equal, refused, unhex, wycheproof_tests

# For each size of digest, the requests that use it.
HMAC = {
    256: ("hmac-sha256", "hmac-verify"),
    384: ("hmac-sha384", "hmac-sha384-verify"),
    512: ("hmac-sha512", "hmac-sha512-verify"),
}
HKDF = {
    256: ("hkdf-extract", "hkdf-expand"),
    384: ("hkdf-extract384", "hkdf-expand384"),
}
NO_HKDF_512 = "kdf has no HKDF over SHA-512"

TRUNCATED_NOTE = "truncated tag: compared as a prefix of the HMAC, and verify must refuse it"
TRUNCATED_WHY = "truncated tag: the verify functions take whole tags only"


def tag_checks(
    bits: int, key: str, message: str, tag: str, valid: bool, truncated: bool
) -> list[Check]:
    """The verify functions take only whole tags, so a truncated tag is compared here as a prefix of
    the HMAC, and verify must refuse it whether it is valid or not."""
    hmac, verify = HMAC[bits]
    if truncated:
        how = "prefix" if valid else "not-prefix"
        verdict = refused("tag-mismatch", verify, key, message, tag, why=TRUNCATED_WHY)
    else:
        how = "equal" if valid else "not-equal"
        verdict = (
            check("ok", verify, key, message, tag)
            if valid
            else refused("tag-mismatch", verify, key, message, tag)
        )
    return [check(tag, hmac, key, message, how=how), verdict]


def hmac_rfc(bits: int) -> Callable[[dict[str, Any]], Iterator[Case]]:
    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        for c in doc["cases"]:
            truncated = "truncate_bytes" in c
            if truncated and len(c["expect"]) != 2 * c["truncate_bytes"]:
                raise ValueError(f"{c['id']}: expect is not truncate_bytes long")
            yield Case(
                c["id"],
                tag_checks(bits, c["key"], c["data"], c["expect"], True, truncated),
                note=TRUNCATED_NOTE if truncated else None,
            )

    return cases


def wycheproof_hmac(bits: int) -> Callable[[dict[str, Any]], Iterator[Case]]:
    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        for group, c in wycheproof_tests(doc):
            name = f"tcId {c['tcId']}"
            if c["result"] not in ("valid", "invalid"):
                raise ValueError(f"{name}: unexpected result {c['result']!r}")
            if len(c["tag"]) * 4 != group["tagSize"]:
                raise ValueError(f"{name}: the tag is not tagSize bits")
            truncated = group["tagSize"] != bits
            valid = c["result"] == "valid"
            yield Case(
                name,
                tag_checks(bits, c["key"], c["msg"], c["tag"], valid, truncated),
                note=TRUNCATED_NOTE if truncated else None,
            )

    return cases


def hkdf_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        if c["hash"] != "sha256":
            yield Case(c["id"], skip=f"the hash is {c['hash']}; kdf has HKDF over SHA-256 and SHA-384")
            continue
        extract, expand = HKDF[256]
        prk, okm = c["expect"]["prk"], c["expect"]["okm"]
        yield Case(
            c["id"],
            [
                check(prk, extract, c["salt"], c["ikm"]),
                check(okm, expand, prk, c["info"], c["length"]),
            ],
        )


def expand_after_extract(expand: str, c: dict[str, Any]) -> Any:
    """The file publishes no pseudorandom key, so expand is fed the one just extracted."""

    def follow(answers: list[str]) -> Steps:
        prk = answers[0]
        if c["result"] == "valid":
            yield [check(c["okm"], expand, prk, c["info"], c["size"])]
        else:
            yield [refused("size", expand, prk, c["info"], c["size"])]

    return follow


def wycheproof_hkdf(bits: int) -> Callable[[dict[str, Any]], Iterator[Case]]:
    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        for _, c in wycheproof_tests(doc):
            name = f"tcId {c['tcId']}"
            if c["result"] not in ("valid", "invalid"):
                raise ValueError(f"{name}: unexpected result {c['result']!r}")
            if c["result"] == "invalid" and "SizeTooLarge" not in c["flags"]:
                raise ValueError(f"{name}: invalid for a reason this mapping does not know")
            if bits not in HKDF:
                yield Case(name, skip=NO_HKDF_512)
                continue
            extract, expand = HKDF[bits]
            yield Case(
                name,
                [accepted(extract, c["salt"], c["ikm"])],
                follow=expand_after_extract(expand, c),
            )

    return cases


def pbkdf2_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        fields = (c["password"], c["salt"], c["iterations"], c["dk_len"])
        yield Case(c["id"], [check(c["expect"], "pbkdf2", *fields)])


def wycheproof_pbkdf2(doc: dict[str, Any]) -> Iterator[Case]:
    for _, c in wycheproof_tests(doc):
        if c["result"] != "valid":
            raise ValueError(f"tcId {c['tcId']}: unexpected result {c['result']!r}")
        fields = (c["password"], c["salt"], c["iterationCount"], c["dkLen"])
        yield Case(f"tcId {c['tcId']}", [check(c["dk"], "pbkdf2", *fields)])


def scram_exchange(c: dict[str, Any]) -> Any:
    """RFC 5802 section 3. The crates compute every HMAC, hash, key and base64 text; this file
    joins the messages and xors the client key with the client signature. It compares the published
    proof and messages itself too, so that they are checked whatever `ct-equal` answers."""

    def follow(first: list[str]) -> Steps:
        salted, gs2_header = first
        client_key, server_key = yield [
            accepted("hmac-sha256", salted, b"Client Key".hex()),
            accepted("hmac-sha256", salted, b"Server Key".hex()),
        ]
        [stored_key] = yield [accepted("sha256", client_key)]

        client_first = bytes.fromhex(c["client_first_message"])
        if not client_first.startswith(b"n,,"):
            raise ValueError(f"{c['id']}: the client uses channel binding")
        channel = unhex(gs2_header)
        without_proof = b"c=" + channel + b",r=" + bytes.fromhex(c["combined_nonce"])
        auth = b",".join(
            [client_first[3:], bytes.fromhex(c["server_first_message"]), without_proof]
        ).hex()
        server_signature = c["expect"]["server_signature"]
        client_signature, _, _ = yield [
            accepted("hmac-sha256", stored_key, auth),
            check(server_signature, "hmac-sha256", server_key, auth),
            check("ok", "hmac-verify", server_key, auth, server_signature),
        ]

        pairs = zip(unhex(client_key), unhex(client_signature), strict=True)
        proof = bytes(a ^ b for a, b in pairs).hex()
        must_equal(f"{c['id']} client_proof", c["expect"]["client_proof"], proof)
        proof_text, signature_text, _ = yield [
            accepted("base64-encode", proof),
            accepted("base64-encode", server_signature),
            check("true", "ct-equal", proof, c["expect"]["client_proof"]),
        ]

        client_final = (without_proof + b",p=" + unhex(proof_text)).hex()
        server_final = (b"v=" + unhex(signature_text)).hex()
        must_equal(
            f"{c['id']} client_final_message", c["expect"]["client_final_message"], client_final
        )
        must_equal(
            f"{c['id']} server_final_message", c["expect"]["server_final_message"], server_final
        )
        yield [
            check("true", "ct-equal", client_final, c["expect"]["client_final_message"]),
            check("true", "ct-equal", server_final, c["expect"]["server_final_message"]),
        ]

    return follow


def scram(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        yield Case(
            c["id"],
            [
                accepted("pbkdf2", c["password"], c["salt"], c["iterations"], 32),
                accepted("base64-encode", b"n,,".hex()),
            ],
            follow=scram_exchange(c),
        )
