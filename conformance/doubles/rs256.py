"""RS256 in the standard library, for the test issuer only.

The key comes from a fixed seed so every run publishes the same JWKS. It is a public test key:
anyone can derive it from this file. Never point a real deployment at this issuer.
"""

import base64
import functools
import hashlib
import json
import random

KEY_ID = "conformance-1"
EXPONENT = 65537
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _probably_prime(n, rng, rounds=32):
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while d % 2 == 0:
        d, s = d // 2, s + 1
    for _ in range(rounds):
        x = pow(rng.randrange(2, n - 1), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits, rng):
    while True:
        # Two top bits set, so the product of two primes has exactly twice the bits.
        n = rng.getrandbits(bits) | (3 << (bits - 2)) | 1
        if n % EXPONENT != 1 and _probably_prime(n, rng):
            return n


@functools.lru_cache(maxsize=1)
def key():
    """(modulus, private exponent) of the fixed 2048-bit test key."""
    rng = random.Random("conformance issuer test key")
    p, q = _prime(1024, rng), _prime(1024, rng)
    return p * q, pow(EXPONENT, -1, (p - 1) * (q - 1))


def jwks():
    n, _ = key()
    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": KEY_ID,
                "n": b64url(n.to_bytes(256, "big")),
                "e": b64url(EXPONENT.to_bytes(3, "big")),
            }
        ]
    }


def _encoded(message):
    digest = _SHA256_PREFIX + hashlib.sha256(message).digest()
    return b"\x00\x01" + b"\xff" * (256 - len(digest) - 3) + b"\x00" + digest


def sign_jwt(claims):
    header = {"alg": "RS256", "typ": "JWT", "kid": KEY_ID}
    signed = ".".join(b64url(json.dumps(part, separators=(",", ":")).encode()) for part in (header, claims))
    n, d = key()
    signature = pow(int.from_bytes(_encoded(signed.encode()), "big"), d, n).to_bytes(256, "big")
    return f"{signed}.{b64url(signature)}"


def verify_jwt(token):
    """The claims of a token this key signed, or ValueError."""
    signed, _, signature = token.rpartition(".")
    raw = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
    n, _ = key()
    if pow(int.from_bytes(raw, "big"), EXPONENT, n).to_bytes(256, "big") != _encoded(signed.encode()):
        raise ValueError("bad signature")
    payload = signed.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
