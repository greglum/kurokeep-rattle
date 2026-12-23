"""A reader of certificates (RFC 5280, section 4) that shares nothing with crates/x509 but the rules, which are in the README of
that crate. The first thing that is wrong gives the reason, in the order of that README. `Refused` is what the rules say about a
certificate, and nothing else raises it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

RSA_KEY, ED25519 = bytes.fromhex("300d06092a864886f70d0101010500"), bytes.fromhex("300506032b6570")
# id-ecPublicKey with the named curve (RFC 5480, section 2.1.1): the kind, and the length of an uncompressed point.
EC_KEYS = {
    bytes.fromhex("301306072a8648ce3d020106082a8648ce3d030107"): ("p256", 65),
    bytes.fromhex("301006072a8648ce3d020106052b81040022"): ("p384", 97),
}


class Refused(Exception):
    """The rules refuse this certificate or chain, for this reason."""


def need(condition: bool, reason: str = "Malformed") -> None:
    if not condition:
        raise Refused(reason)


def elements(data: bytes, reason: str) -> list[tuple[int, bytes, bytes]]:
    """The elements that fill `data`: the tag, the contents, and all the bytes of each."""
    out, at = [], 0
    while at < len(data):
        need(at + 2 <= len(data) and data[at] & 31 != 31, reason)
        size, start = data[at + 1], at + 2
        if size >= 128:
            count = size - 128
            need(1 <= count <= 4 and start + count <= len(data) and data[start] != 0, reason)
            size, start = int.from_bytes(data[start : start + count], "big"), start + count
            need(size >= 128 and size >= 1 << (8 * (count - 1)), reason)
        need(start + size <= len(data), reason)
        out.append((data[at], data[start : start + size], data[at : start + size]))
        at = start + size
    return out


def one(data: bytes, tag: int, reason: str = "Malformed") -> bytes:
    """The contents of the only element."""
    found = elements(data, reason)
    need(len(found) == 1 and found[0][0] == tag, reason)
    return found[0][1]


def shortest(number: bytes) -> bool:
    return len(number) == 1 or len(number) > 1 and not (number[0] == 0 and number[1] < 128 or number[0] == 255 and number[1] >= 128)


def moment(tag: int, text: bytes) -> int:
    """Seconds since 1970. UTCTime is for 1950 to 2049. GeneralizedTime is read for every year: an authority writes it only
    from 2050, but a client has to read both forms (section 4.1.2.5)."""
    digits = {23: 12, 24: 14}.get(tag, 0)
    need(digits > 0 and len(text) == digits + 1 and text[:-1].isdigit() and text[-1:] == b"Z")
    whole = text[:-1].decode()
    if tag == 23:
        whole = ("19" if whole >= "50" else "20") + whole
    parts = [int(whole[:4])] + [int(whole[i : i + 2]) for i in range(4, 14, 2)]
    year, month, day, hour, minute, second = parts
    days = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    need(1 <= month <= 12 and 1 <= day <= days[month - 1] and hour < 24 and minute < 60 and second < 60)
    return int(datetime(*parts, tzinfo=timezone.utc).timestamp())


@dataclass
class Certificate:
    signed: bytes
    algorithm: bytes
    issuer: bytes
    start: int
    end: int
    subject: bytes
    key: tuple[str, bytes]
    extensions: dict[int, bytes]
    critical: set[int]
    signature: bytes


def read_key(info: bytes) -> tuple[str, bytes]:
    """The kind, and the subjectPublicKeyInfo or the bytes of the key."""
    parts = elements(info, "Malformed")
    need([p[0] for p in parts] == [0x30, 3], "UnsupportedKey")
    algorithm, key = parts[0][2], parts[1][1][1:]
    need(parts[1][1][:1] == b"\x00", "UnsupportedKey")
    if algorithm == RSA_KEY:
        numbers = elements(one(key, 0x30, "UnsupportedKey"), "UnsupportedKey")
        need([n[0] for n in numbers] == [2, 2], "UnsupportedKey")
        need(all(shortest(n[1]) and n[1][0] < 128 for n in numbers), "UnsupportedKey")
        return "rsa", info
    if algorithm in EC_KEYS:
        # Only the form is checked here. Whether the point is on the curve is a question for whoever uses the key.
        kind, length = EC_KEYS[algorithm]
        need(len(key) == length and key[0] == 4, "UnsupportedKey")
        return kind, key
    need(algorithm == ED25519 and len(key) == 32, "UnsupportedKey")
    return "ed25519", key


PRINTABLE = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 '()+,-./:=?")


def ascii_only(text: bytes) -> bool:
    return all(byte < 0x80 for byte in text)


def decodes(text: bytes, codec: str) -> bool:
    try:
        text.decode(codec)
        return True
    except UnicodeDecodeError:
        return False


# The types of a string, by tag, and whether it may hold this text.
STRINGS = {
    0x0C: lambda text: decodes(text, "utf-8"),
    0x12: lambda text: set(text) <= set(b"0123456789 "),
    0x13: lambda text: set(text) <= PRINTABLE,
    0x16: ascii_only,
    # Two bytes for each character, and no surrogates: UTF-16 without its pairs.
    0x1E: lambda text: len(text) % 2 == 0 and not any(0xD8 <= high <= 0xDF for high in text[::2]),
    # Four bytes for each character, which `utf-32` checks: up to U+10FFFF, and no surrogates.
    0x1C: lambda text: decodes(text, "utf-32-be"),
}


def is_identifier(content: bytes) -> bool:
    """The contents of an OBJECT IDENTIFIER: at least one number, each complete and without a leading zero digit."""
    if not content or content[-1] >= 0x80:
        return False
    return all(byte != 0x80 or i > 0 and content[i - 1] >= 0x80 for i, byte in enumerate(content))


# The crate's own limits, which are in its README. The RFC has none for these, but for the length of a name in the DNS (RFC 1035,
# section 2.3.4).
MOST_BYTES, MOST_PARTS, MOST_NAMES, MOST_PURPOSES, MOST_SUBTREES, MOST_DNS = 65536, 32, 2048, 64, 1024, 253


def check_name(name: bytes, reason: str) -> None:
    """Name (section 4.1.2.4), from its tag on."""
    parts = elements(one(name, 0x30, reason), reason)
    need(len(parts) <= MOST_PARTS, reason)
    for tag, content, _ in parts:
        need(tag == 0x31, reason)
        attributes = elements(content, reason)
        need(len(attributes) > 0, reason)
        written = [a[2] for a in attributes]
        # DER sorts the elements of a SET OF, and shorter ones as if zeros followed (X.690, section 11.6).
        size = max(map(len, written))
        padded = [w.ljust(size, b"\0") for w in written]
        need(padded == sorted(padded) and len(set(written)) == len(written), reason)
        for kind, words, _ in attributes:
            need(kind == 0x30, reason)
            fields = elements(words, reason)
            need(len(fields) == 2 and fields[0][0] == 6 and is_identifier(fields[0][1]), reason)
            value_tag, text, _ = fields[1]
            need(len(text) > 0 and STRINGS.get(value_tag, lambda _: True)(text), reason)


def check_general_name(tag: int, content: bytes, bad: str) -> None:
    """One entry of subjectAltName (section 4.2.1.6)."""
    need(tag in (0xA0, 0x81, 0x82, 0xA3, 0xA4, 0xA5, 0x86, 0x87, 0x88), bad)
    if tag in (0x81, 0x86):
        need(ascii_only(content), bad)
    elif tag == 0x82:
        need(all(0x20 <= byte < 0x7F for byte in content) and len(content) <= MOST_DNS, bad)
    elif tag == 0xA4:
        check_name(content, bad)
    elif tag == 0x87:
        need(len(content) in (4, 16), bad)
    elif tag == 0x88:
        need(is_identifier(content), bad)


LETTERS_AND_DIGITS = set(b"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


def is_host(name: bytes) -> bool:
    """The preferred name syntax (RFC 1034, section 3.5, and RFC 1123, section 2.1), without a dot at the end. The underscore
    isn't in it. A name whose last label is a number would be an address."""
    labels = name.split(b".")
    good = all(1 <= len(part) <= 63 and set(part) <= LETTERS_AND_DIGITS | {0x2D} and part[0] != 0x2D and part[-1] != 0x2D
               for part in labels)
    return good and len(name) <= 253 and not labels[-1].isdigit()


def is_mapped(address: bytes) -> bool:
    """An IPv4 address that is written as one of IPv6 (RFC 4291, section 2.5.5.2)."""
    return len(address) == 16 and address[:12] == bytes(10) + b"\xff\xff"


def check_base(tag: int, content: bytes, bad: str) -> None:
    """The base of a subtree (section 4.2.1.10). A dNSName is a host name or empty. The section has the form with a dot at the
    start only for URIs, and there it means the names below: it is read in the same way here. An iPAddress is an address and a mask in the
    style of RFC 4632, so its ones come first. An IPv4 address has the form of 8 bytes, and not one inside of `::ffff:0:0/96`."""
    if tag == 0x82:
        need(content == b"" or is_host(content.removeprefix(b".")), bad)
    elif tag == 0x87:
        need(len(content) in (8, 32), bad)
        mask = "".join(f"{byte:08b}" for byte in content[len(content) // 2 :])
        need("01" not in mask and not is_mapped(content[: len(content) // 2]), bad)
    else:
        check_general_name(tag, content, bad)


def check_constraints(value: bytes, bad: str) -> None:
    """nameConstraints (section 4.2.1.10): one or two lists of subtrees, each of which is only a base."""
    fields = elements(one(value, 0x30, bad), bad)
    need([f[0] for f in fields] in ([0xA0], [0xA1], [0xA0, 0xA1]), bad)
    for _, subtrees, _ in fields:
        trees = elements(subtrees, bad)
        need(1 <= len(trees) <= MOST_SUBTREES, bad)
        for tag, tree, _ in trees:
            base = elements(tree, bad) if tag == 0x30 else []
            need(len(base) == 1, bad)
            check_base(base[0][0], base[0][1], bad)


def check_extension(number: int, value: bytes) -> None:
    """The extensions that the crate reads (section 4.2.1)."""
    bad = "BadExtension"
    if number == 19:
        parts = elements(one(value, 0x30, bad), bad)
        need([p[0] for p in parts] in ([], [1], [1, 2]), bad)
        need(not parts or parts[0][1] == b"\xff", bad)
        need(len(parts) < 2 or len(parts[1][1]) == 1 and parts[1][1][0] < 128, bad)
    elif number == 15:
        bits = one(value, 3, bad)
        need(2 <= len(bits) <= 3 and bits[0] < 8 and bits[-1] & -bits[-1] == 1 << bits[0], bad)
        need(len(bits) == 2 or bits[0] == 7, bad)  # There are 9 bits.
    elif number == 37:
        parts = elements(one(value, 0x30, bad), bad)
        need(1 <= len(parts) <= MOST_PURPOSES and all(p[0] == 6 and is_identifier(p[1]) for p in parts), bad)
    elif number == 17:
        parts = elements(one(value, 0x30, bad), bad)
        need(1 <= len(parts) <= MOST_NAMES, bad)
        for tag, content, _ in parts:
            check_general_name(tag, content, bad)
    elif number == 30:
        check_constraints(value, bad)


def check_key_id(number: int, value: bytes, bad: str) -> None:
    """subjectKeyIdentifier (section 4.2.1.2) or authorityKeyIdentifier (section 4.2.1.1). Nothing uses them, so they are only
    read if they are critical, which they may be in the certificate of a root."""
    if number == 14:
        one(value, 4, bad)
        return
    parts = elements(one(value, 0x30, bad), bad)
    # authorityCertIssuer and authorityCertSerialNumber: both or none.
    need([p[0] for p in parts] in ([], [0x80], [0xA1, 0x82], [0x80, 0xA1, 0x82]), bad)
    if len(parts) >= 2:
        names = elements(parts[-2][1], bad)
        need(len(names) > 0, bad)
        for tag, content, _ in names:
            check_general_name(tag, content, bad)
        need(shortest(parts[-1][1]), bad)


def read_extensions(items: bytes, root: bool) -> tuple[dict[int, bytes], set[int]]:
    """The values of the extensions under id-ce, by their last number, and which of them are critical."""
    bad = "BadExtension"
    parts = elements(items, bad)
    need(1 <= len(parts) <= 64, bad)
    found, critical = {}, []
    listed = []
    for tag, content, _ in parts:
        need(tag == 0x30, bad)
        fields = elements(content, bad)
        need([f[0] for f in fields] in ([6, 4], [6, 1, 4]) and is_identifier(fields[0][1]), bad)
        need(len(fields) == 2 or fields[1][1] == b"\xff", bad)
        listed.append((fields[0][1], len(fields) == 3, fields[-1][1]))
    need(len({oid for oid, _, _ in listed}) == len(listed), "DuplicateExtension")
    # Nothing here compares the key identifiers, so they may only be critical in a root.
    known = {15, 17, 19, 30, 37} | ({14, 35} if root else set())
    for oid, is_critical, value in listed:
        standard = len(oid) == 3 and oid[:2] == b"\x55\x1d"
        need(not is_critical or standard and oid[2] in known, "UnknownCriticalExtension")
        if standard:
            found[oid[2]] = value
            critical += [oid[2]] if is_critical else []
    # policyConstraints has to be critical (section 4.2.1.11), and a critical one isn't known here.
    need(36 not in found, "NotCritical")
    for number in {14, 35} & set(critical):
        check_key_id(number, found[number], bad)
    for number, value in found.items():
        check_extension(number, value)
    return found, set(critical)


def is_authority(extensions: dict[int, bytes]) -> bool:
    return 19 in extensions and len(one(extensions[19], 0x30)) > 0


def read(der: bytes, root: bool = False) -> Certificate:
    """`root` is for the certificate of a trust anchor, which may be of version 1, may have no extensions, and may have critical
    key identifiers."""
    need(len(der) <= MOST_BYTES, "TooLarge")
    outer = elements(one(der, 0x30), "Malformed")
    need([p[0] for p in outer] == [0x30, 0x30, 3] and outer[2][1][:1] == b"\x00")
    algorithm = elements(outer[1][1], "Malformed")
    need(1 <= len(algorithm) <= 2 and algorithm[0][0] == 6 and is_identifier(algorithm[0][1]))
    fields = elements(outer[0][1], "Malformed")
    third = len(fields) > 0 and fields[0][0] == 0xA0
    need(third or root, "UnsupportedVersion")
    if third:
        need(fields[0][1] == b"\x02\x01\x02", "UnsupportedVersion")
        fields = fields[1:]
    need([f[0] for f in fields[:6]] == [2, 0x30, 0x30, 0x30, 0x30, 0x30] and shortest(fields[0][1]))
    need(fields[1][2] == outer[1][2], "AlgorithmMismatch")
    check_name(fields[2][2], "Malformed")
    check_name(fields[4][2], "Malformed")
    times = elements(fields[3][1], "Malformed")
    need(len(times) == 2)
    start, end = (moment(t[0], t[1]) for t in times)
    key = read_key(fields[5][1])
    if key[0] == "rsa":
        key = ("rsa", fields[5][2])
    more = fields[6:]
    extensions, critical = {}, set()
    if more or not root:
        need(third and [f[0] for f in more] == [0xA3])
        items = one(more[0][1], 0x30)
        need(not root or len(items) > 0)
        extensions, critical = read_extensions(items, root)
    issuer, subject = fields[2], fields[4]
    named = len(subject[1]) > 0 or 17 in critical and not is_authority(extensions)
    need(len(issuer[1]) > 0 and named, "EmptyName")
    if root:
        # With extensions it has to say that it is one of an authority: cA is TRUE (section 4.2.1.9). keyUsage has keyCertSign if it is there.
        need(not more or is_authority(extensions), "AnchorNotAuthority")
        need(15 not in extensions or one(extensions[15], 3)[1] & 0x04 != 0, "AnchorNotAuthority")
    return Certificate(outer[0][2], fields[1][2], issuer[2], start, end, subject[2], key, extensions, critical, outer[2][1][1:])
