"""Known disagreements between crates/x509 and x509-limbo. Each case here is still run: it must get
exactly the answer below, which the suite does not accept, and the run counts it apart from the cases
that pass. A case whose answer changes fails the run, so that its line is looked at again. So does a
disagreement that is not listed here.

Measured on 2026-12-23 against crates/x509 as of this change, with the suite at commit 815c1fbd, and
with what a client of the public web asks: the fields of `public_policy`, but no rules for public suffixes
and no limit for the lifetime. The suite has no list, and leaves that are valid for years. `ok`
means that the crate accepts what the suite refuses, and `refused` that it refuses what the suite
accepts. Each finding is a choice of the crate, see the decisions in its README. A number is not used
again for another finding, so some are missing.
"""

from __future__ import annotations

# finding -> (why the two differ, the crate's answer, the cases)
FINDINGS: dict[str, tuple[str, str, list[str]]] = {
    "F3": ("of a trust anchor only the dates, the purposes, the path length and name constraints are checked, and an "
           "extKeyUsage with serverAuth is taken; it needs basicConstraints with cA, but the other rules for authorities "
           "are not applied to it", "ok", [
        "rfc5280::aki::cross-signed-root-missing-aki",
        "rfc5280::root-non-critical-basic-constraints",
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
    "F5": ("the serial number is not held to 1 to 20 bytes of a positive number; nothing uses it", "ok", [
        "rfc5280::serial::too-long",
        "rfc5280::serial::zero",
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
        "webpki::eku::ee-anyeku",
        "webpki::eku::ee-critical-eku",
        "webpki::malformed-aia",
        "webpki::san::san-critical-with-nonempty-subject",
    ]),
    "F9": ("a leaf that is marked as an authority is refused, a rule of this crate", "refused LeafIsAuthority", [
        "rfc5280::ca-as-leaf",
        "pathlen::validation-ignores-pathlen-in-leaf",
    ]),
    "F12": ("a leaf without extKeyUsage is refused, as the CA/B Forum rules want it and RFC 5280 does not. With "
            "LeafPurpose::IfPresent it is accepted", "refused WrongPurpose", [
        "rfc5280::eku::ee-without-eku",
    ]),
    "F13": ("a key identifier of a trust anchor may be critical: old roots have that, and nothing uses it", "ok", [
        "rfc5280::aki::critical-aki",
        "rfc5280::ski::critical-ski",
    ]),
    "F14": ("the suite names no public suffixes, and the crate checks only those that the caller lists. With co.uk in "
            "the list it refuses this chain, which a probe checks", "ok", [
        "webpki::san::public-suffix-multi-label-wildcard-san",
    ]),
    "F16": ("nameConstraints that is not critical is processed and not refused, as in the other case about it, "
            "webpki::nc::permitted-dns-match-noncritical", "ok", [
        "rfc5280::nc::permitted-dns-match-noncritical",
    ]),
    "F17": ("a dNSName in nameConstraints with a dot at the start holds the names below it. RFC 5280 has that form only for "
            "URIs, but authorities write it, and other implementations read it so. The name of this chain is below", "ok", [
        "rfc5280::nc::invalid-dnsname-leading-period",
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
