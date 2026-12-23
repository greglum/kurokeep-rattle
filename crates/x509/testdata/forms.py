"""The cases about nameConstraints for the forms of name that constraints.py has nothing about: directoryName, a dNSName with a dot at
the start, IPv4 addresses that are written as those of IPv6, and forms that the crate doesn't process."""

from __future__ import annotations

from pathlib import Path

from build import *
from cases import HOST, NOW
from constraints import NEVER, NO, OK, Entry, address, host, limits, mail, names

ORGANIZATION, COMMON, EMAIL = "55040a", "550403", "2a864886f70d010901"


def part(attribute: str, text: str, tag: int = 12) -> bytes:
    """A RelativeDistinguishedName with one attribute."""
    return tlv(0x31, seq(oid(attribute), tlv(tag, text.encode())))


def directory(*parts: bytes) -> Entry:
    return tlv(0xA4, seq(*parts))


def forms(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    root, middle, low, leaf = (Key(folder, f"d-{k}") for k in ("root", "int", "low", "leaf"))
    ca, good = [basic(), CERTIFIES], [SIGNS, purposes(SERVER)]
    mine = host(HOST)

    def add(label, issuer, signer, subject, key, extensions):
        pool[label] = certificate(issuer, signer, subject, key.info, [*extensions, *linked(signer, key.info)])
        return label

    def case(ident, below, expect, why, *anchors, server=HOST, ip=None, **asked):
        """`below` is the leaf and then the certificates between."""
        c = dict(id="forms_" + ident, kind="chain", why=why, leaf=below[0], intermediates=below[1:], anchors=list(anchors) or ["d-root"],
                 now=NOW, most=8, policy=policy(**asked), expect=expect)
        c.update({"ip": ip} if ip else {"host": server})
        out.append(c)

    def server(label, *entries, subject="d leaf", critical=b""):
        return add("d-leaf" + label, "d int", middle, subject, leaf, [names(*entries, critical=critical), *good])

    def under(ident, end, expect, why, permitted=None, excluded=None, critical=TRUE, **asked):
        """The certificate between has these constraints."""
        label = add("d-" + ident.replace("_", "-"), "d root", root, "d int", middle, [*ca, limits(permitted, excluded, critical)])
        case(ident, [end, label], expect, why, **asked)
        return label

    one = server("", mine)
    nobody = server("-nobody", mine, subject=seq(), critical=TRUE)
    ours, theirs = part(ORGANIZATION, "Kurokeep Test"), part(ORGANIZATION, "Another Test")
    add("d-root", "d root", root, "d root", root, ca)

    # directoryName. A Name begins with all the parts of the base, and each part is the same bytes (section 7.1).
    group = under("directory", one, OK, "The subject begins with the part of the base.", [directory(ours)])
    under("directory_itself", one, OK, "The subject is the base.", [directory(ours, part(COMMON, "d leaf"))])
    under("directory_every", one, OK, "A base without parts permits each Name.", [directory()])
    under("directory_other", one, NO, "The subject has another organization.", [directory(theirs)])
    under("directory_longer", one, NO, "The base has a part more.", [directory(ours, part(COMMON, "d leaf"), part(COMMON, "more"))])
    under("directory_last_part", one, NO, "The base has the last part of the subject, and not the first.", [directory(part(COMMON, "d leaf"))])
    under("directory_two", one, OK, "One of two is enough.", [directory(theirs), directory(ours)])
    under("directory_other_type", one, NO, "The same text as a PrintableString. The RFC lets a client compare the text.",
          [directory(part(ORGANIZATION, "Kurokeep Test", 19))])
    under("directory_other_case", one, NO, "Other capitals. The RFC lets a client ignore them.", [directory(part(ORGANIZATION, "KUROKEEP TEST"))])
    under("directory_not_critical", one, NO, "It counts if it isn't critical too.", [directory(theirs)], critical=b"")
    under("directory_excluded", one, NO, "The subject is in it.", None, [directory(ours)])
    others = under("directory_excluded_other", one, NO,
                   "Only another organization is excluded. The crate can't tell that no other way to write it is the same.", None, [directory(theirs)])
    case("directory_excluded_nobody", [nobody, others], OK, "The subject is empty, and no other directoryName is there.")
    case("directory_nobody", [nobody, "d-directory-other"], OK, "The same for one that is permitted.")
    named = server("-named", mine, directory(ours, part(COMMON, "another name")), subject=seq(), critical=TRUE)
    case("directory_in_names", [named, group], OK, "A directoryName of subjectAltName.")
    case("directory_in_names_other", [named, "d-directory-other"], NO, "The same, with another organization.")
    case("directory_in_names_excluded", [named, others], NO, "And with one that is excluded.")
    # What an authority with a limit in its certificate has: a domain and an organization, and no e-mail and no address.
    under("technically_constrained", one, OK, "Each form is limited, and what is there is permitted.",
          [host("example.com"), directory(ours)], [mail(""), address("00" * 8), address("00" * 32)])
    under("technically_constrained_other", one, NO, "The same for another organization.",
          [host("example.com"), directory(theirs)], [mail(""), address("00" * 8), address("00" * 32)])

    # The names of the authorities between.
    def lower(ident, subject, *more, issuer="d high", signer=low):
        return add("d-low-" + ident, issuer, signer, subject, middle, [*ca, *more])

    high = add("d-high", "d root", root, "d high", low, [*ca, limits([directory(ours)])])
    case("directory_of_authority", [one, lower("plain", "d int"), high], OK, "Both have the organization.")
    elsewhere = seq(theirs, part(COMMON, "d int"))
    add("d-leaf-elsewhere", elsewhere, middle, "d leaf", leaf, [names(mine), *good])
    case("directory_of_authority_other", ["d-leaf-elsewhere", lower("elsewhere", elsewhere), high], NO, "The lower one has another.")

    # A form that isn't processed counts only if a certificate below has it.
    postbox = add("d-high-mail", "d root", root, "d high", low, [*ca, limits([mail("example.com")])])
    writes = seq(ours, tlv(0x31, seq(oid(EMAIL), tlv(22, b"ca@example.com"))), part(COMMON, "d int"))
    add("d-leaf-of-writer", writes, middle, "d leaf", leaf, [names(mine), *good])
    case("mail_of_authority", ["d-leaf-of-writer", lower("mail", writes), postbox], NEVER,
         "The lower one has no subjectAltName, and an emailAddress in its subject.")
    case("mail_of_authority_with_names", ["d-leaf-of-writer", lower("mail-names", writes, names(host("ca.example.com"))), postbox], OK,
         "It has a subjectAltName, so its subject doesn't count.")
    other_name = tlv(0xA0, oid("2a03"), tlv(0xA0, tlv(12, b"x")))
    with_other = server("-other-name", mine, other_name)
    strange = under("other_name", one, OK, "otherName is excluded, and none is there.", None, [other_name])
    case("other_name_there", [with_other, strange], NEVER, "One is there.")

    # A dNSName with a dot at the start: each name below it, and not the name itself.
    itself, wild = server("-itself", host("example.com")), server("-wild", host("*.example.com"))
    any_host, bare = dict(server="a.example.com"), dict(server="example.com")
    dot = under("dot", one, OK, ".example.com permits a name below it.", [host(".example.com")])
    case("dot_itself", [itself, dot], NO, "But not example.com.", **bare)
    case("dot_wildcard", [wild, dot], OK, "Each name of *.example.com is below it.", **any_host)
    under("dot_end_of_label", one, NO, "ample.com is only the end of a label.", [host(".ample.com")])
    under("dot_same_name", one, NO, "The name of the server itself.", [host("." + HOST)])
    out_ = under("dot_excluded", one, NO, "The name is below it.", None, [host(".example.com")])
    case("dot_excluded_itself", [itself, out_], OK, "example.com isn't.", **bare)
    case("dot_excluded_wildcard", [wild, out_], NO, "*.example.com is.", **any_host)
    under("dot_excluded_wildcard_above", wild, OK, "No name of *.example.com is below a.example.com.", None, [host(".a.example.com")], **any_host)
    under("dot_wildcard_above", wild, NO, "And so they aren't permitted.", [host(".a.example.com")], **any_host)

    # ::ffff:10.1.2.3 is an address of IPv4.
    mapped = "00" * 10 + "ffff" + "0a010203"
    written = server("-mapped", mine, address(mapped))
    both = server("-both", mine, address(mapped), address("0a010203"))
    free = add("d-int", "d root", root, "d int", middle, ca)
    case("mapped", [written, free], "WrongName", "No certificate is for such an address.", ip="::ffff:10.1.2.3")
    case("mapped_as_ipv4", [written, free], "WrongName", "Nor is one with it for the address of IPv4.", ip="10.1.2.3")
    case("mapped_beside", [both, free], OK, "The address of IPv4 is there too.", ip="10.1.2.3")
    case("mapped_host", [written, free], OK, "It doesn't matter for a host name.")
    under("mapped_excluded", written, NO, "10.0.0.0/8 is excluded.", None, [address("0a000000ff000000")])
    under("mapped_excluded_6", written, NO, "2001:db8::/32 is: such an address counts as part of each network.",
          None, [address("20010db8" + "00" * 12 + "ffffffff" + "00" * 12)])
    under("mapped_permitted", written, NO, "10.0.0.0/8 is permitted.", [address("0a000000ff000000")])
    under("mapped_permitted_6", written, NO, "Each address of IPv6 is.", [address("00" * 32)])
    under("mapped_for_names", written, OK, "Only names are limited.", [host("example.com")])

    # Bases that are none.
    def reading(ident, base, why, expect="BadExtension"):
        label = "d-base-" + ident.replace("_", "-")
        pool[label] = certificate("d", root, "d", root.info, [*ca, ext(30, seq(tlv(0xA0, seq(base))), TRUE)], signature=lambda _: b"\x00")
        out.append(dict(id="base_" + ident, kind="reading", why=why, certificate=label, expect=expect))

    reading("only_a_dot", host("."), "A dot and no name.")
    reading("two_dots", host("..example.com"), "Two dots at the start.")
    reading("dot_and_wildcard", host(".*.example.com"), "A wildcard after the dot.")
    reading("mapped", address(mapped + "ff" * 16), "An address of IPv4 that is written as one of IPv6.")
    reading("mapped_network", address("00" * 10 + "ffff" + "00" * 4 + "ff" * 12 + "00" * 4), "All of them.")
    reading("directory_without_parts", directory(), "It means each Name.", OK)
    return out
