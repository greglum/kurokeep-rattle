"""The cases about nameConstraints (RFC 5280, section 4.2.1.10): which names the certificates below one may have, for each form of
name, for wildcards, over more than one certificate, from a trust anchor, and how much work it may be."""

from __future__ import annotations

from pathlib import Path

from build import *
from cases import HOST, NOW

OK, NO, NEVER, WORK = "OK", "ForbiddenName", "UnsupportedConstraints", "TooMuchWork"
Entry = bytes


def host(text: str) -> Entry:
    return tlv(0x82, text.encode())


def mail(text: str) -> Entry:
    return tlv(0x81, text.encode())


def uri(text: str) -> Entry:
    return tlv(0x86, text.encode())


def address(text: str) -> Entry:
    """An address of a certificate, or an address and a mask, as hexadecimal."""
    return tlv(0x87, bytes.fromhex(text))


def limits(permitted: list[Entry] | None = None, excluded: list[Entry] | None = None, critical: bytes = TRUE) -> bytes:
    lists = [tlv(tag, *(seq(base) for base in bases)) for tag, bases in ((0xA0, permitted), (0xA1, excluded)) if bases]
    return ext(30, seq(*lists), critical)


def names(*entries: Entry, critical: bytes = b"") -> bytes:
    return ext(17, seq(*entries), critical)


def constraints(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    root, middle, low, leaf = (Key(folder, f"n-{k}") for k in ("root", "int", "low", "leaf"))
    ca = [basic(), CERTIFIES]
    good = [SIGNS, purposes(SERVER)]
    mine = host(HOST)
    directory = tlv(0xA4, name("n leaf"))

    def add(label, issuer, signer, subject, key, extensions):
        pool[label] = certificate(issuer, signer, subject, key.info, [*extensions, *linked(signer, key.info)])
        return label

    def case(ident, below, expect, why, *anchors, server=HOST, ip=None, **asked):
        """`below` is the leaf and then the certificates between."""
        c = dict(id="names_" + ident, kind="chain", why=why, leaf=below[0], intermediates=below[1:], anchors=list(anchors) or ["n-root"],
                 now=NOW, most=8, policy=policy(**asked), expect=expect)
        c.update({"ip": ip} if ip else {"host": server})
        out.append(c)

    # The certificates of servers. All of them are below "n int".
    def server(label, *entries, subject="n leaf", critical=b""):
        return add("n-leaf" + label, "n int", middle, subject, leaf, [names(*entries, critical=critical), *good])

    one = server("", mine)
    two = server("-two", mine, host("other.example.org"))
    wild = server("-wild", host("*.example.com"))
    four = server("-four", address("0a010203"))
    six = server("-six", address("20010db8" + "00" * 11 + "01"))
    all_ = server("-all", mine, address("0a010203"), address("20010db8" + "00" * 11 + "01"))
    with_mail = server("-mail", mine, mail("a@example.com"))
    with_uri = server("-uri", mine, uri("https://example.com/"))
    with_name = server("-directory", mine, directory, subject=seq(), critical=TRUE)
    nobody = server("-nobody", mine, subject=seq(), critical=TRUE)
    dotted = server("-dot", mine, host(".example.com"))
    itself = server("-itself", mine, subject="n int")
    add("n-root", "n root", root, "n root", root, ca)

    def under(ident, end, expect, why, permitted=None, excluded=None, critical=TRUE, **asked):
        """The certificate between has these constraints."""
        label = add("n-" + ident.replace("_", "-"), "n root", root, "n int", middle, [*ca, limits(permitted, excluded, critical)])
        case(ident, [end, label], expect, why, **asked)
        return label

    # dNSName.
    free = under("permitted", one, OK, "example.com is permitted.", [host("example.com")])
    under("permitted_itself", one, OK, "The name itself.", [host(HOST)])
    under("permitted_in_capitals", one, OK, "The case of letters doesn't count.", [host("EXAMPLE.Com")])
    under("permitted_other", one, NO, "Only example.org is permitted.", [host("example.org")])
    under("permitted_end_of_label", one, NO, "ample.com is only the end of a label.", [host("ample.com")])
    under("permitted_longer", one, NO, "A name below that of the server.", [host("a." + HOST)])
    under("permitted_two", one, OK, "One of two is enough.", [host("example.org"), host("example.com")])
    under("permitted_every", one, OK, "The empty name permits each one.", [host("")])
    case("permitted_only_one", [two, free], NO, "The other name of the server isn't permitted.")
    case("permitted_no_host", [dotted, free], NO, "The other name starts with a dot, so it is no name of a host.")
    under("excluded", one, NO, "example.com is excluded.", None, [host("example.com")])
    under("excluded_other", one, OK, "Only example.org is excluded.", None, [host("example.org")])
    under("excluded_end_of_label", one, OK, "ample.com is only the end of a label.", None, [host("ample.com")])
    under("excluded_longer", one, OK, "A name below that of the server.", None, [host("a." + HOST)])
    under("excluded_every", one, NO, "The empty name excludes each one.", None, [host("")])
    under("excluded_and_permitted", one, NO, "What is excluded counts more.", [host("example.com")], [host(HOST)])
    under("excluded_beside", one, OK, "Another name is excluded.", [host("example.com")], [host("other.example.com")])
    under("not_critical", one, NO, "It counts if it isn't critical too.", [host("example.org")], critical=b"")

    # A wildcard.
    any_host = dict(server="a.example.com")
    case("wildcard_permitted", [wild, free], OK, "Every name that *.example.com stands for is.", **any_host)
    part = under("wildcard_permitted_in_part", wild, NO, "Only a.example.com is.", [host("a.example.com")], **any_host)
    under("wildcard_permitted_in_two_parts", wild, NO, "Only two of its names are.", [host("a.example.com"), host("b.example.com")], **any_host)
    under("wildcard_excluded", wild, NO, "Every name is.", None, [host("example.com")], **any_host)
    under("wildcard_excluded_in_part", wild, NO, "b.example.com is, and the certificate is good for it.", None, [host("b.example.com")], **any_host)
    under("wildcard_excluded_below", wild, OK, "b.a.example.com is two labels below.", None, [host("b.a.example.com")], **any_host)

    # iPAddress.
    v4, v6 = dict(ip="10.1.2.3"), dict(ip="2001:db8::1")
    ten, eight = address("0a000000ff000000"), address("20010db8" + "00" * 12 + "ffffffff" + "00" * 12)
    under("network", four, OK, "10.0.0.0/8 is permitted.", [ten], **v4)
    under("network_31", four, OK, "10.1.2.2/31.", [address("0a010202fffffffe")], **v4)
    under("network_beside", four, NO, "10.1.2.4/30.", [address("0a010204fffffffc")], **v4)
    under("network_more_bits", four, OK, "10.1.2.255/24: bits after the mask don't count.", [address("0a0102ffffffff00")], **v4)
    under("network_excluded", four, NO, "10.1.0.0/16.", [ten], [address("0a010000ffff0000")], **v4)
    under("network_excluded_beside", four, OK, "10.2.0.0/16.", [ten], [address("0a020000ffff0000")], **v4)
    under("network_6", six, OK, "2001:db8::/32 is permitted.", [eight], **v6)
    under("network_6_excluded", six, NO, "The same is excluded.", None, [eight], **v6)
    under("network_4_for_6", six, NO, "Both are iPAddress, so only what is permitted may be there.", [address("00" * 8)], **v6)
    under("network_4_excluded_for_6", six, OK, "Every IPv4 address is excluded.", None, [address("00" * 8)], **v6)
    under("networks", all_, OK, "One for each address, and the name of the server.", [ten, eight, host("example.com")])
    under("network_for_names", one, OK, "A name isn't an iPAddress.", [ten])
    case("for_addresses", [all_, free], OK, "And an address isn't a dNSName.", **v4)

    # The forms that aren't processed count only if a certificate below has one, critical or not.
    strict = under("mail_critical", one, OK, "rfc822Name isn't processed, and none is there.", [mail("example.com")])
    case("mail_critical_there", [with_mail, strict], NEVER, "One is there.")
    under("mail_critical_excluded", one, OK, "The same, excluded, beside a dNSName that is fine.", [host("example.com")], [mail("example.com")])
    soft = under("mail_not_critical", one, OK, "No certificate below has one.", [mail("example.com")], critical=b"")
    case("mail_not_critical_there", [with_mail, soft], NEVER, "The certificate of the server has one.")
    urls = under("uri_not_critical_there", with_uri, NEVER, "The same for uniformResourceIdentifier.", None, [uri("example.org")], critical=b"")
    case("uri_not_critical", [with_mail, urls], OK, "Another form is there.")
    people = under("directory_not_critical", one, OK, "The subject is the one that is permitted.", [directory], critical=b"")
    case("directory_not_critical_no_subject", [nobody, people], OK, "The subject is empty.")
    case("directory_not_critical_in_names", [with_name, people], OK, "The subject is empty, and subjectAltName has it.")
    both_forms = under("mail_and_forbidden", one, NO, "No rfc822Name is there, and the dNSName isn't permitted.", [mail("example.com"), host("example.org")])
    case("mail_and_forbidden_there", [with_mail, both_forms], NEVER, "The form is looked at first.")

    # More than one certificate between. "n int" is the lower one here.
    def lower(ident, *more, subject="n int", key=middle):
        return add("n-low-" + ident, "n high", low, subject, key, [*ca, *more])

    def upper(ident, *more):
        return add("n-high-" + ident, "n root", root, "n high", low, [*ca, *more])

    plain, com, org = lower("plain"), limits([host("example.com")]), limits([host("example.org")])
    high_com, high_org = upper("com", com), upper("org", org)
    case("above", [one, plain, high_com], OK, "The upper one permits the name.")
    case("above_other", [one, plain, high_org], NO, "The upper one doesn't.")
    case("above_excluded", [one, lower("com", com), upper("not-com", limits(None, [host(HOST)]))], NO, "The upper one excludes what the lower one permits.")
    case("above_and_below", [one, lower("server", limits([host(HOST)])), high_com], OK, "Both permit it.")
    case("above_wider", [one, lower("com-too", com), high_org], NO, "Only the lower one permits it.")
    case("below_wider", [one, lower("org", org), high_com], NO, "Only the upper one permits it.")
    case("excluded_by_each", [two, lower("not-a", limits(None, [host("a.example.com")])), upper("not-org", limits(None, [host("example.org")]))],
         NO, "What is excluded adds up.")
    named = names(host("ca.example.org"))
    case("of_authority", [one, lower("named", named), high_com], NO, "The lower one has a name that isn't permitted.")
    add("n-named", "n root", root, "n int", middle, [*ca, named, com])
    case("of_itself", [one, "n-named"], OK, "Its own name isn't below it.")
    add("n-again", "n int", middle, "n int", middle, [*ca, named])
    case("of_self_issued", [one, "n-again", free], OK, "A self-issued certificate may have any name (section 6.1.3).")
    case("of_self_issued_leaf", [itself, part], NO, "But not the last one.")
    case("mail_of_authority", [one, plain, upper("mail", limits([mail("example.com")], critical=b""))], OK,
         "The lower one has no subjectAltName, and no emailAddress in its subject.")

    # Trust anchors.
    def anchor(ident, *more):
        return add("n-root-" + ident, "n root", root, "n root", root, [*ca, *more])

    add("n-int", "n root", root, "n int", middle, ca)
    root_com, root_org = anchor("com", com), anchor("org", org)
    case("anchor", [one, "n-int"], OK, "The anchor permits the name.", root_com)
    case("anchor_other", [one, "n-int"], NO, "It doesn't.", root_org)
    case("anchor_excluded", [one, "n-int"], NO, "It excludes it.", anchor("not-com", limits(None, [host("example.com")])))
    case("anchor_far", [one, plain, "n-high-com"], NO, "It counts for all below.", root_org)
    case("anchor_and_authority", [one, free], NO, "Only the certificate between permits it.", root_org)
    case("anchor_mail", [one, "n-int"], OK, "rfc822Name isn't processed, and none is there.", anchor("mail", limits([mail("example.com")])))
    case("anchor_mail_there", [with_mail, "n-int"], NEVER, "One is there.", "n-root-mail")
    case("anchor_mail_not_critical", [one, "n-int"], OK, "The same, not critical.",
         anchor("mail-too", limits([host("example.com"), mail("example.com")], critical=b"")))
    case("anchor_second", [one, "n-int"], OK, "The second anchor permits it.", root_org, root_com)
    case("anchor_both_other", [with_mail, "n-int"], NO, "The error is that of the first one.", root_org, "n-root-mail")
    case("anchor_of_leaf", ["n-direct"], NO, "Nothing is between.", root_org)
    add("n-direct", "n root", root, "n leaf", leaf, [names(mine), *good])

    # The limit for the work: the names of all certificates, times the subtrees of all of them and of the anchor. The subject of each
    # certificate counts as a name.
    both = add("n-two-trees", "n root", root, "n int", middle, [*ca, limits([host("example.com")], [host("example.org")])])
    case("work", [one, both], OK, "Three names, one of them in subjectAltName, and two subtrees.", work=6)
    case("work_over", [one, both], WORK, "One less.", work=5)
    case("work_two_names", [two, "n-permitted-two"], WORK, "Four names and two subtrees.", work=7)
    case("work_two_names_enough", [two, "n-permitted-two"], OK, "The same.", work=8)
    case("work_of_authority", [one, "n-named"], WORK, "The names of the certificates between count: four, and one subtree.", work=3)
    case("work_none", [one, "n-int"], OK, "There are no subtrees.", work=0)
    case("work_with_anchor", [one, both], OK, "Two subtrees, and one of the anchor.", root_com, work=9)
    case("work_with_anchor_over", [one, both], WORK, "One less.", root_com, work=8)
    case("work_second_anchor", [one, both], OK, "The second anchor has no subtrees.", root_com, "n-root", work=6)
    case("work_of_what_is_not_used", [one, "n-int", both], WORK, "What was sent above the anchor counts too: four names and two subtrees.", work=7)
    return out
