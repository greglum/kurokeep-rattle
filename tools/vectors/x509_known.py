"""Known disagreements between crates/x509 and x509-limbo. Each case here is still run: it must get
exactly the answer below, which the suite does not accept, and the run counts it apart from the cases
that pass. A case whose answer changes fails the run, so that its line is looked at again.

Measured on the tree b2dd2854543c89a7f54bd628d41f1d165f1a4215 of crates/x509, with the suite at
commit 815c1fbd. `ok` means that the crate accepts what the suite refuses.
"""

from __future__ import annotations

# finding -> (what it is, the crate's answer, the cases)
FINDINGS: dict[str, tuple[str, str, list[str]]] = {
    "F1": ("name constraints of a trust anchor are not applied", "ok", [
        "rfc5280::nc::excluded-dns-match-second",
        "rfc5280::nc::excluded-ipv4-match",
        "rfc5280::nc::excluded-ipv6-match",
        "rfc5280::nc::excluded-match-permitted-and-excluded",
        "rfc5280::nc::excluded-self-issued-leaf",
        "rfc5280::nc::invalid-dnsname-leading-period",
        "rfc5280::nc::invalid-dnsname-wildcard",
        "rfc5280::nc::invalid-ipv4-address",
        "rfc5280::nc::invalid-ipv6-address",
        "rfc5280::nc::permitted-dns-match-noncritical",
        "rfc5280::nc::permitted-ip-mismatch",
        "pathological::nc-dos-1",
        "pathological::nc-dos-2",
    ]),
    "F2": ("the dates of a trust anchor are not checked", "ok", [
        "rfc5280::validity::expired-root",
    ]),
    "F3": ("other rules for certificates of authorities are not checked on a trust anchor", "ok", [
        "rfc5280::aki::critical-aki",
        "rfc5280::aki::cross-signed-root-missing-aki",
        "rfc5280::ca-empty-subject",
        "rfc5280::root-missing-basic-constraints",
        "rfc5280::root-non-critical-basic-constraints",
        "rfc5280::ski::critical-ski",
        "rfc5280::ski::root-missing-ski",
        "webpki::aki::root-with-aki-all-fields",
        "webpki::aki::root-with-aki-authoritycertissuer",
        "webpki::aki::root-with-aki-authoritycertserialnumber",
        "webpki::aki::root-with-aki-missing-keyidentifier",
        "webpki::aki::root-with-aki-ski-mismatch",
        "webpki::eku::root-has-eku",
    ]),
    "F4": ("the key identifier extensions are not required below the anchor", "ok", [
        "rfc5280::aki::leaf-missing-aki",
        "rfc5280::aki::intermediate-missing-aki",
        "rfc5280::ski::intermediate-missing-ski",
    ]),
    "F5": ("rules of RFC 5280 for what an authority issues are not checked on the leaf", "ok", [
        "rfc5280::leaf-ku-keycertsign",
        "rfc5280::san::noncritical-with-empty-subject",
        "rfc5280::serial::too-long",
        "rfc5280::serial::zero",
    ]),
    "F6": ("policyConstraints that are not critical are skipped", "ok", [
        "rfc5280::pc::ica-noncritical-pc",
    ]),
    "F7": ("the common name is not compared with subjectAltName (CA/B Forum rule)", "ok", [
        "webpki::cn::case-mismatch",
        "webpki::cn::ipv4-hex-mismatch",
        "webpki::cn::ipv4-leading-zeros-mismatch",
        "webpki::cn::ipv6-non-rfc5952-mismatch",
        "webpki::cn::ipv6-uncompressed-mismatch",
        "webpki::cn::ipv6-uppercase-mismatch",
        "webpki::cn::not-in-san",
        "webpki::cn::punycode-not-in-san",
        "webpki::cn::utf8-vs-punycode-mismatch",
    ]),
    "F8": ("other rules of the CA/B Forum, stricter than RFC 5280, are not applied", "ok", [
        "webpki::ee-basicconstraints-ca",
        "webpki::eku::ee-anyeku",
        "webpki::eku::ee-critical-eku",
        "webpki::eku::ee-without-eku",
        "webpki::forbidden-rsa-key-not-divisible-by-8-in-leaf",
        "webpki::forbidden-weak-rsa-in-leaf",
        "webpki::malformed-aia",
        "webpki::san::public-suffix-multi-label-wildcard-san",
        "webpki::san::san-critical-with-nonempty-subject",
    ]),
    "F9": ("a certificate of an authority as leaf has no digitalSignature", "refused WrongUsage", [
        "rfc5280::ca-as-leaf",
        "pathlen::validation-ignores-pathlen-in-leaf",
    ]),
    "F10": ("no other path is looked for when the given one fails", "refused Expired", [
        "pathological::multiple-chains-expired-intermediate",
    ]),
}

# case id -> (finding, the crate's answer)
KNOWN: dict[str, tuple[str, str]] = {
    case: (finding, answer)
    for finding, (_, answer, cases) in FINDINGS.items()
    for case in cases
}
if len(KNOWN) != sum(len(cases) for _, _, cases in FINDINGS.values()):
    raise ValueError("a case is in two findings")
