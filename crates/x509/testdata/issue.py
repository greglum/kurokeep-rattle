"""Five chains of root, intermediate and server certificate, issued by the openssl command."""

from __future__ import annotations

from pathlib import Path

from build import openssl

COMMON = "/O=Kurokeep Test/CN="

ROOT = """basicConstraints=critical,CA:TRUE
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
"""
INTERMEDIATE = """basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,digitalSignature,keyCertSign,cRLSign
extendedKeyUsage=serverAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
"""
LEAF = """basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth,clientAuth
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
subjectAltName=DNS:server.example.com,DNS:*.wild.example.com,IP:192.0.2.7,IP:2001:db8::7,email:ops@example.com
"""

RSA = ("-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
KINDS = {
    "rsa": (RSA, ("-sha256",)),
    "pss": (RSA, ("-sha256", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:32", "-sigopt", "rsa_mgf1_md:sha256")),
    "ec": (("-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256"), ("-sha256",)),
    "ed": (("-algorithm", "ED25519"), ()),
}
# The one of strict.py. The others belong to cases.py.
P384 = (("-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-384"), ("-sha384",))


def issue(folder: Path, label: str, subject: str, signer: str | None, serial: int, start: str, end: str, text: str, how) -> bytes:
    """The certificate for the key `label`, signed by `signer`, or by itself."""
    key, request, out = (str(folder / f"{label}{e}") for e in (".key", ".csr", ".der"))
    extensions = folder / f"{label}.ext"
    extensions.write_text(text)
    openssl("req", "-new", "-key", key, "-subj", COMMON + subject, *(h for h in how), "-out", request)
    by = ("-key", key) if signer is None else ("-CA", str(folder / f"{signer}.der"), "-CAkey", str(folder / f"{signer}.key"))
    openssl(
        "x509", "-req", "-in", request, *by, "-set_serial", str(serial), "-not_before", start, "-not_after", end,
        "-extfile", str(extensions), *how, "-outform", "DER", "-out", out,
    )
    return Path(out).read_bytes()


def chain(folder: Path, kind: str, made_with: tuple | None = None) -> dict[str, bytes]:
    key, how = made_with or KINDS[kind]
    for role in ("root", "int", "leaf"):
        openssl("genpkey", *key, "-out", str(folder / f"{kind}-{role}.key"))
    r, i, leaf = (f"{kind}-{x}" for x in ("root", "int", "leaf"))
    return {
        r: issue(folder, r, f"{kind} root", None, 1, "20260101000000Z", "20551231235959Z", ROOT, how),
        i: issue(folder, i, f"{kind} intermediate", r, 2, "20260101000000Z", "20401231235959Z", INTERMEDIATE, how),
        leaf: issue(folder, leaf, "cn-only.example.com", i, 3, "20260601000000Z", "20270601000000Z", LEAF, how),
    }


# What `chain` runs, for the note of the stored file.
COMMANDS = (
    "openssl genpkey KEY -out ROLE.key; openssl req -new -key ROLE.key -subj '/O=Kurokeep Test/CN=NAME' SIGN -out ROLE.csr; "
    "openssl x509 -req -in ROLE.csr -CA ISSUER.der -CAkey ISSUER.key -set_serial N -not_before START -not_after END "
    "-extfile ROLE.ext SIGN -outform DER -out ROLE.der (for the root, -key root.key in the place of -CA and -CAkey). "
    + " ".join(f"{kind}: KEY is `{' '.join(key)}`, SIGN is `{' '.join(how)}`." for kind, (key, how) in KINDS.items())
    + " The extensions of the root, the intermediate and the leaf: "
    + " / ".join("; ".join(text.split("\n")[:-1]) for text in (ROOT, INTERMEDIATE, LEAF))
)
