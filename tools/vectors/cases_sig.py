"""Mappings for signatures: Ed25519, ECDSA over P-256 and RSA, and the DER reader on the keys and
signatures that come as DER."""

from __future__ import annotations

from typing import Any, Callable, Iterator

from core import Case, Check, Steps, accepted, check, refused, wycheproof_tests
from der_check import two_integers

HASHES = {"SHA-256": "sha256", "SHA-384": "sha384", "SHA-512": "sha512"}
HASH_BYTES = {"sha256": 32, "sha384": 48, "sha512": 64}
ODD_HEX = "the file's msg or signature has an odd number of hex digits, so it is no byte string"
SMALL_ORDER ="small-order public key, which verify_strict refuses by design"
ED25519_LENGTH = "not 64 bytes; the API takes exactly 64, so vecrun refuses before the call"


def both_ed25519(public: str, message: str, signature: str, expected: str) -> list[Check]:
    fields = (public, message, signature)
    ops = ("ed25519-verify", "ed25519-verify-strict")
    if expected == "ok":
        return [check("ok", op, *fields) for op in ops]
    why = ED25519_LENGTH if expected == "signature-length" else None
    return [refused(expected, op, *fields, why=why) for op in ops]


def ed25519_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        signature = c["expect"]["signature"]
        yield Case(c["id"], both_ed25519(c["public_key"], c["msg"], signature, "ok"))


def wycheproof_ed25519(doc: dict[str, Any]) -> Iterator[Case]:
    """The two functions differ only on the "acceptable" cases with a key of small order, which
    `verify` takes and `verify_strict` refuses (crates/ed25519/README.md)."""
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        public, message, signature = group["publicKey"]["pk"], c["msg"], c["sig"]
        result, flags = c["result"], c["flags"]
        if result not in ("valid", "invalid", "acceptable"):
            raise ValueError(f"{name}: unexpected result {result!r}")
        if len(signature) != 128:
            if result != "invalid":
                raise ValueError(f"{name}: a {result} signature that is not 64 bytes")
            yield Case(name, both_ed25519(public, message, signature, "signature-length"))
            continue
        if result == "acceptable" and "SmallOrderPublicKey" in flags:
            fields = (public, message, signature)
            yield Case(
                name,
                [
                    check("ok", "ed25519-verify", *fields),
                    refused("signature", "ed25519-verify-strict", *fields, why=SMALL_ORDER),
                ],
            )
            continue
        if result == "acceptable" and flags != ["MixedOrderPublicKey"]:
            raise ValueError(f"{name}: acceptable for a reason this mapping does not know")
        expected = "signature" if result == "invalid" else "ok"
        yield Case(name, both_ed25519(public, message, signature, expected))


def cavp_ecdsa(doc: dict[str, Any]) -> Iterator[Case]:
    """NIST CAVP. With SHA-384 or SHA-512 the number signed is the first 32 bytes of the hash (FIPS
    186-5, section 6.4), which goes to `p256::verify` as a digest."""
    for c in doc["cases"]:
        public = "04" + c["qx"] + c["qy"]
        signature = c["r"] + c["s"]
        if len(signature) != 128:
            raise ValueError(f"{c['id']}: r or s is not 32 bytes")
        valid = c["expect"]["valid"]

        def verdict(op: str, message: str, public: str = public, signature: str = signature,
                    valid: bool = valid) -> Check:
            if valid:
                return check("ok", op, public, message, signature)
            return refused("signature", op, public, message, signature)

        if c["hash"] == "sha256":
            yield Case(c["id"], [verdict("p256-verify-message", c["msg"])])
        elif c["hash"] in HASH_BYTES:
            yield Case(c["id"], [accepted(c["hash"], c["msg"])], follow=truncated_digest(verdict))
        else:
            raise ValueError(f"{c['id']}: unknown hash {c['hash']!r}")


def truncated_digest(verdict: Callable[[str, str], Check]) -> Any:
    def follow(answers: list[str]) -> Steps:
        yield [verdict("p256-verify-digest", answers[0][:64])]

    return follow


def wycheproof_ecdsa_der(doc: dict[str, Any]) -> Iterator[Case]:
    """The signature is DER. What an invalid one is refused for comes from this tool's own strict
    reading of the DER, so the crate's reader has to agree with it case by case."""
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if c["result"] not in ("valid", "invalid") or group["sha"] != "SHA-256":
            raise ValueError(f"{name}: unexpected result or hash")
        fields = (group["publicKey"]["uncompressed"], c["msg"], c["sig"])
        numbers = two_integers(bytes.fromhex(c["sig"]))
        if c["result"] == "valid":
            expected = check("ok", "p256-verify-der", *fields)
        elif numbers is None:
            expected = refused("der", "p256-verify-der", *fields)
        elif max(len(n) for n in numbers) > 32:
            expected = refused("integer-too-long", "p256-verify-der", *fields)
        else:
            expected = refused("signature", "p256-verify-der", *fields)
        yield Case(name, [expected])


def wycheproof_ecdsa_p1363(doc: dict[str, Any]) -> Iterator[Case]:
    """The signature is r and s, 32 bytes each."""
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if c["result"] not in ("valid", "invalid") or group["sha"] != "SHA-256":
            raise ValueError(f"{name}: unexpected result or hash")
        fields = (group["publicKey"]["uncompressed"], c["msg"], c["sig"])
        if c["result"] == "valid":
            expected = check("ok", "p256-verify-message", *fields)
        elif len(c["sig"]) != 128:
            why = "not 64 bytes, so it is no r and s; vecrun refuses before the call"
            expected = refused("signature-length", "p256-verify-message", *fields, why=why)
        else:
            expected = refused("signature", "p256-verify-message", *fields)
        yield Case(name, [expected])


def magnitude(hex_number: str) -> str:
    """A number without the zero bytes before it, such as the sign byte of a DER INTEGER: `rsa`
    takes n and e in this form and refuses others."""
    return bytes.fromhex(hex_number).lstrip(b"\0").hex()


def cavp_rsa(scheme: str) -> Callable[[dict[str, Any]], Iterator[Case]]:
    """NIST CAVP. A PSS signature with another salt length than the hash is refused by the crate's
    policy, though the file calls it valid."""

    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        op = f"rsa-{scheme}-verify"
        for c in doc["cases"]:
            if len(c["msg"]) % 2 or len(c["signature"]) % 2:
                yield Case(c["id"], skip=ODD_HEX)
                continue
            size = HASH_BYTES[c["hash"]]
            other_salt = scheme == "pss" and c["salt_len"] != size
            fields = (c["hash"], magnitude(c["n"]), magnitude(c["e"]), c["msg"], c["signature"])
            why = f"salt of {c['salt_len']} bytes with {c['hash']}: policy" if other_salt else None
            if c["expect"]["valid"] and not other_salt:
                yield Case(c["id"], [check("ok", op, *fields)])
            else:
                yield Case(c["id"], [refused("signature", op, *fields, why=why)])

    return cases


def wycheproof_rsa(scheme: str) -> Callable[[dict[str, Any]], Iterator[Case]]:
    """The keys are the `publicKey` numbers of each group."""

    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        op = f"rsa-{scheme}-verify"
        for group, c in wycheproof_tests(doc):
            name = f"tcId {c['tcId']}"
            result, flags = c["result"], c["flags"]
            if result not in ("valid", "invalid", "acceptable"):
                raise ValueError(f"{name}: unexpected result {result!r}")
            hash_name = HASHES[group["sha"]]
            why = None
            if scheme == "pss":
                if group["mgfSha"] != group["sha"] or group["sLen"] != HASH_BYTES[hash_name]:
                    why = "other PSS parameters than MGF1 with the hash and a salt of its size: policy"
            if result == "acceptable":
                if flags != ["MissingNull"]:
                    raise ValueError(f"{name}: acceptable for a reason this mapping does not know")
                why = "DigestInfo without its NULL: policy"
            public = group["publicKey"]
            fields = (
                hash_name,
                magnitude(public["modulus"]),
                magnitude(public["publicExponent"]),
                c["msg"],
                c["sig"],
            )
            if result == "valid" and why is None:
                yield Case(name, [check("ok", op, *fields)])
            else:
                yield Case(name, [refused("signature", op, *fields, why=why)])

    return cases


def wycheproof_rsa_keys(doc: dict[str, Any]) -> Iterator[Case]:
    """Each group also gives its key as a DER RSAPublicKey: SEQUENCE of the two numbers. The DER
    reader must get the numbers that the group states."""
    for index, group in enumerate(doc["testGroups"]):
        public = group["publicKey"]
        numbers = f"{magnitude(public['modulus'])} {magnitude(public['publicExponent'])}"
        der = group["publicKeyAsn"]
        yield Case(f"group {index} publicKeyAsn", [check(numbers, "der-two-integers", der)])
