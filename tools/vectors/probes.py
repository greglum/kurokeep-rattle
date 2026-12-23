"""Handwritten self-check. None of these is a published vector. They reach requests and limits that
no file under vectors/ reaches, and coverage.py requires them for every request. Digests, HMAC,
HKDF and PBKDF2 are computed here with `hashlib` and `hmac`; the other expected values are in
probes_data.py or written out below."""

from __future__ import annotations

from typing import Iterator

from core import Case
from probes_caps import cap_probes
from probes_keys import kdf_probes
from probes_signatures import signature_probes
from probes_text import text_probes
from probes_x509 import x509_probes


def probes() -> Iterator[Case]:
    yield from kdf_probes()
    yield from signature_probes()
    yield from text_probes()
    yield from x509_probes()
    yield from cap_probes()
