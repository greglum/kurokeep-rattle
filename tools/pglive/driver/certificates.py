"""Makes the keys and the certificates for one run. They are gone in the end, and none is in the repository.

usage: certificates.py FOLDER

For each NAME there are NAME.crt and NAME.key, and a line `NAME SHA256` in the file `pins`, for the server's own certificate.
The names say with what the certificate is signed. Most are signed with their own key.
"""

import hashlib
import ssl
import subprocess
import sys

DAYS = "2"
NAME = "/CN=pglive"
# The name of a certificate, the key, and what `openssl req` is told about the signature.
OWN = [
    ("rsa_sha256", "rsa", ["-sha256"]),
    ("rsa_sha384", "rsa", ["-sha384"]),
    ("rsa_sha512", "rsa", ["-sha512"]),
    ("rsa_sha1", "rsa", ["-sha1"]),
    ("rsa_md5", "rsa", ["-md5"]),
    ("pss_sha256", "rsa", ["-sha256", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:digest"]),
    ("pss_sha384", "rsa", ["-sha384", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:digest"]),
    # The salt is as long as it can be, and not as long as the hash.
    ("pss_long_salt", "rsa", ["-sha256", "-sigopt", "rsa_padding_mode:pss", "-sigopt", "rsa_pss_saltlen:max"]),
    ("p256_sha256", "p256", ["-sha256"]),
    ("p256_sha512", "p256", ["-sha512"]),
    ("p256_sha224", "p256", ["-sha224"]),
    ("p256_sha1", "p256", ["-sha1"]),
    ("p384_sha384", "p384", ["-sha384"]),
    ("ed25519", "ed25519", []),
    # Of the man in the middle, who has other keys.
    ("middle", "middle", ["-sha256"]),
    ("middle_ed25519", "middle_ed25519", []),
]
KEYS = {
    "rsa": ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
    "middle": ["RSA", "-pkeyopt", "rsa_keygen_bits:2048"],
    "p256": ["EC", "-pkeyopt", "ec_paramgen_curve:P-256"],
    "p384": ["EC", "-pkeyopt", "ec_paramgen_curve:P-384"],
    "ed25519": ["ED25519"],
    "middle_ed25519": ["ED25519"],
}


def openssl(*arguments):
    subprocess.run(["openssl", *arguments], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def copy(source, target):
    with open(source, "rb") as one, open(target, "wb") as other:
        other.write(one.read())


def main():
    folder = sys.argv[1]
    for name, how in KEYS.items():
        openssl("genpkey", "-algorithm", *how, "-out", f"{folder}/{name}.secret")
    for name, key, how in OWN:
        openssl("req", "-x509", "-new", "-key", f"{folder}/{key}.secret", *how, "-subj", NAME, "-days", DAYS,
                "-addext", "subjectAltName=DNS:pglive", "-out", f"{folder}/{name}.crt")
        copy(f"{folder}/{key}.secret", f"{folder}/{name}.key")

    # A chain: the certificate of an authority, and one that it signed. The leaf's key and the signature on it have
    # different hashes, so whoever takes the wrong one is found out.
    openssl("req", "-x509", "-new", "-key", f"{folder}/p384.secret", "-sha384", "-subj", "/CN=pglive authority",
            "-days", DAYS, "-out", f"{folder}/authority.crt")
    openssl("req", "-new", "-key", f"{folder}/p256.secret", "-sha256", "-subj", NAME, "-out", f"{folder}/request")
    with open(f"{folder}/extensions", "w") as out:
        out.write("subjectAltName=DNS:pglive\n")
    openssl("x509", "-req", "-in", f"{folder}/request", "-CA", f"{folder}/authority.crt", "-CAkey",
            f"{folder}/p384.secret", "-set_serial", "7", "-sha384", "-days", DAYS, "-extfile", f"{folder}/extensions",
            "-out", f"{folder}/leaf.crt")
    with open(f"{folder}/chain_sha384.crt", "wb") as out:
        for part in ["leaf", "authority"]:
            with open(f"{folder}/{part}.crt", "rb") as one:
                out.write(one.read())
    copy(f"{folder}/p256.secret", f"{folder}/chain_sha384.key")

    # Without an extension this is a certificate of version 1, which x509 refuses.
    openssl("x509", "-req", "-in", f"{folder}/request", "-signkey", f"{folder}/p256.secret", "-sha256", "-days", DAYS,
            "-out", f"{folder}/version1.crt")
    copy(f"{folder}/p256.secret", f"{folder}/version1.key")

    with open(f"{folder}/pins", "w") as out:
        for name in [one[0] for one in OWN] + ["chain_sha384", "version1"]:
            with open(f"{folder}/{name}.crt") as text:
                first = text.read().split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----\n"
            out.write(f"{name} {hashlib.sha256(ssl.PEM_cert_to_DER_cert(first)).hexdigest()}\n")


main()
