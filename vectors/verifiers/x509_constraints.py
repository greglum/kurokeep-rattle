"""Name constraints for the verifier of x509/certificates.json, written from RFC 5280, sections 4.2.1.10, 6.1.3 (b) and (c) and
6.1.4 (g), and not from crates/x509.

A dNSName is a list of labels here, the last one first. A wildcard stands for one label that can be any, so the rule for `*.x` is
asked about all the names that it stands for: some of them inside an excluded subtree refuses it, and only all of them inside
one permitted subtree lets it through.
"""

from __future__ import annotations

from .x509_read import Certificate, Refused, elements, is_host, is_mapped, one

DNS, IP, MAIL, DIRECTORY = 0x82, 0x87, 0x81, 0xA4
READ = (DNS, IP, DIRECTORY)
EMAIL_ADDRESS = bytes.fromhex("2a864886f70d010901")
Entry = tuple[int, bytes]


def labels(name: bytes) -> list[bytes]:
    """Without the case of ASCII letters. The empty constraint has no labels."""
    return name.lower().split(b".")[::-1] if name else []


def dns_inside(name: bytes, base: bytes) -> tuple[bool, bool]:
    """Whether some and whether all of the names that this one stands for are in the subtree: "Any DNS name that can be constructed
    by simply adding zero or more labels to the left-hand side of the name satisfies the name constraint". With a dot at the start
    of the base it is one or more labels, as the section says for a URI."""
    top, more = labels(base.removeprefix(b".")), int(base[:1] == b".")
    if not name.startswith(b"*."):
        found = labels(name)
        same = found[: len(top)] == top and len(found) >= len(top) + more
        # What isn't in the preferred name syntax, such as `.example.com`, isn't made by adding labels.
        return same, same and is_host(name)
    parent = labels(name[2:])
    every = parent[: len(top)] == top
    # The subtree starts at one of the names right below the parent, and has that name too.
    one_of_them = not more and len(top) == len(parent) + 1 and top[:-1] == parent and top[-1] != b""
    return every or one_of_them, every and is_host(name[2:])


def directory_inside(name: bytes, base: bytes) -> tuple[bool, bool]:
    """Whether a Name may be and whether it is below the base. Section 7.1: each RelativeDistinguishedName of the base is the same as
    that of the name, from the first on. The same bytes are the same name. Other bytes may be too, as text may be written in several
    ways, and nothing here can tell. So the name may always be in it, and is in it only with the same bytes."""
    parts, first = ([p[2] for p in elements(one(n, 0x30), "Malformed")] for n in (name, base))
    return True, parts[: len(first)] == first


def ip_inside(address: bytes, base: bytes) -> bool:
    """`base` is an address and a mask of the same length (RFC 4632 style)."""
    half = len(base) // 2
    if len(address) != half:
        return False
    number, network, mask = (int.from_bytes(part, "big") for part in (address, base[:half], base[half:]))
    return number & mask == network & mask


def inside(entry: Entry, base: Entry) -> tuple[bool, bool]:
    if entry[0] != base[0] or entry[0] not in READ:
        return False, False
    if entry[0] == DNS:
        return dns_inside(entry[1], base[1])
    if entry[0] == DIRECTORY:
        return directory_inside(entry[1], base[1])
    same = ip_inside(entry[1], base[1])
    # Whoever wrote the constraint may have thought of such an address as one of IPv4 or of IPv6.
    return (True, False) if is_mapped(entry[1]) else (same, same)


def subtrees(value: bytes) -> tuple[list[Entry], list[Entry]]:
    """The bases of permittedSubtrees and of excludedSubtrees."""
    lists: dict[int, list[Entry]] = {0xA0: [], 0xA1: []}
    for tag, content, _ in elements(one(value, 0x30), "Malformed"):
        for _, tree, _ in elements(content, "Malformed"):
            [(kind, base, _)] = elements(tree, "Malformed")
            lists[tag].append((kind, base))
    return lists[0xA0], lists[0xA1]


def entries_of(certificate: Certificate) -> list[Entry]:
    """The entries of subjectAltName."""
    value = certificate.extensions.get(17)
    return [] if value is None else [(p[0], p[1]) for p in elements(one(value, 0x30), "Malformed")]


def names_of(certificate: Certificate) -> list[Entry]:
    """The subject, if it isn't empty, and those entries. The common name doesn't count as a dNSName, here as in the rest of the README."""
    subject = [(DIRECTORY, certificate.subject)] if one(certificate.subject, 0x30) else []
    return subject + entries_of(certificate)


def forms_of(certificate: Certificate) -> set[int]:
    """The forms of name that the certificate has. Without a subjectAltName, an emailAddress in the subject is an rfc822Name."""
    found = {tag for tag, _ in names_of(certificate)}
    if 17 not in certificate.extensions:
        for _, attributes, _ in elements(one(certificate.subject, 0x30), "Malformed"):
            for _, words, _ in elements(attributes, "Malformed"):
                if elements(words, "Malformed")[0][1] == EMAIL_ADDRESS:
                    found.add(MAIL)
    return found


def is_allowed(entry: Entry, permitted: list[Entry], excluded: list[Entry]) -> bool:
    """An excluded subtree counts, whatever is permitted. If there are permitted subtrees of the form, one holds the name."""
    if any(inside(entry, base)[0] for base in excluded):
        return False
    same_form = [base for base in permitted if base[0] == entry[0]]
    return not same_form or any(inside(entry, base)[1] for base in same_form)


def is_self_issued(certificate: Certificate) -> bool:
    return certificate.issuer == certificate.subject


def check_names(value: bytes, leaf: Certificate, between: list[Certificate]) -> None:
    """Every certificate below the one with this nameConstraints. A self-issued one is passed over, but not the leaf (6.1.3)."""
    below = [leaf] + [c for c in between if not is_self_issued(c)]
    permitted, excluded = subtrees(value)
    unread = {tag for tag, _ in permitted + excluded if tag not in READ}
    # Section 4.2.1.10: a client that doesn't process a form that is constrained and that appears below has to refuse. It has to if the
    # extension is critical, and the crate does it in any case.
    if any(unread & forms_of(c) for c in below):
        raise Refused("UnsupportedConstraints")
    if not all(is_allowed(entry, permitted, excluded) for c in below for entry in names_of(c)):
        raise Refused("ForbiddenName")


def count_names(leaf: Certificate, middle: list[Certificate]) -> int:
    """The entries of subjectAltName, and the subject of each certificate, also if it is empty."""
    return sum(1 + len(entries_of(c)) for c in [leaf, *middle])


def count_subtrees(certificate: Certificate) -> int:
    value = certificate.extensions.get(30)
    return 0 if value is None else sum(map(len, subtrees(value)))
