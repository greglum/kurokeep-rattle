"""Verifier for RFC 8448 TLS 1.3 key schedule and record traces."""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Any

from .common import from_hex, hkdf_expand, hkdf_extract


def verify_tls13_rfc8448(doc: dict[str, Any]) -> tuple[int, int]:
    """Recompute every RFC 8446 key schedule secret, traffic key/IV, Finished MAC,
    and decrypt every protected record across all 5 RFC 8448 traces."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    def hkdf_expand_label(secret: bytes, label: bytes, context: bytes, length: int) -> bytes:
        full_label = b"tls13 " + label
        info = (
            struct.pack("!H", length)
            + bytes([len(full_label)])
            + full_label
            + bytes([len(context)])
            + context
        )
        return hkdf_expand("sha256", secret, info, length)

    def derive_secret(secret: bytes, label: bytes, transcript_bytes: bytes) -> bytes:
        return hkdf_expand_label(secret, label, hashlib.sha256(transcript_bytes).digest(), 32)

    def assert_eq(cid: str, field: str, got: bytes, expect_map: dict[str, str]) -> None:
        if got.hex() != expect_map[field]:
            raise AssertionError(f"{cid}: {field} mismatch:\n  got:    {got.hex()}\n  expect: {expect_map[field]}")

    def decrypt_tls13_record(key: bytes, iv: bytes, seq: int, record: bytes, exp_payload: bytes, exp_ctype: int, cid: str) -> None:
        aad = record[:5]
        ct_and_tag = record[5:]
        nonce = bytes(a ^ b for a, b in zip(iv, seq.to_bytes(12, "big")))
        inner = AESGCM(key).decrypt(nonce, ct_and_tag, aad)
        # Strip trailing zero padding per RFC 8446 Section 5.4
        i = len(inner) - 1
        while i >= 0 and inner[i] == 0:
            i -= 1
        if i < 0 or inner[i] != exp_ctype:
            raise AssertionError(f"{cid}: decrypted TLSInnerPlaintext content_type mismatch")
        if inner[:i] != exp_payload:
            raise AssertionError(f"{cid}: decrypted TLSInnerPlaintext payload mismatch")

    passed = 0
    for c in doc["cases"]:
        cid = c["id"]
        msgs = c["messages"]
        exp = c["expect"]
        zero32 = b"\x00" * 32

        # 1. Key exchange (X25519 or P-256)
        if c.get("client_initial_group") == "x25519":
            ci_priv = X25519PrivateKey.from_private_bytes(from_hex(c["client_initial_ephemeral_private"]))
            ci_pub = ci_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            assert_eq(cid, "client_initial_public_key", ci_pub, exp)

        if c["group"] == "x25519":
            c_priv = X25519PrivateKey.from_private_bytes(from_hex(c["client_ephemeral_private"]))
            s_priv = X25519PrivateKey.from_private_bytes(from_hex(c["server_ephemeral_private"]))
            c_pub = c_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            s_pub = s_priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            shared = c_priv.exchange(X25519PublicKey.from_public_bytes(s_pub))
            assert shared == s_priv.exchange(X25519PublicKey.from_public_bytes(c_pub))
        elif c["group"] == "secp256r1":
            c_priv = ec.derive_private_key(int(c["client_ephemeral_private"], 16), ec.SECP256R1())
            s_priv = ec.derive_private_key(int(c["server_ephemeral_private"], 16), ec.SECP256R1())
            c_pub = c_priv.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
            s_pub = s_priv.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
            shared = c_priv.exchange(ec.ECDH(), s_priv.public_key())
            assert shared == s_priv.exchange(ec.ECDH(), c_priv.public_key())
        else:
            raise ValueError(f"Unsupported group {c['group']}")

        assert_eq(cid, "client_public_key", c_pub, exp)
        assert_eq(cid, "server_public_key", s_pub, exp)
        assert_eq(cid, "shared_secret", shared, exp)

        # 2. Early secret + optional PSK binder + 0-RTT early traffic keys
        psk = from_hex(c["psk"]) if "psk" in c else zero32
        early_secret = hkdf_extract("sha256", zero32, psk)
        assert_eq(cid, "early_secret", early_secret, exp)

        early_key = early_iv = None
        if "psk" in c:
            binder_key = derive_secret(early_secret, b"res binder", b"")
            assert_eq(cid, "binder_key", binder_key, exp)
            binder_fin_key = hkdf_expand_label(binder_key, b"finished", b"", 32)
            assert_eq(cid, "binder_finished_key", binder_fin_key, exp)
            ch_prefix_hash = hashlib.sha256(from_hex(msgs["client_hello_prefix"])).digest()
            psk_binder = hmac.new(binder_fin_key, ch_prefix_hash, hashlib.sha256).digest()
            assert_eq(cid, "psk_binder", psk_binder, exp)

            ch_full = from_hex(msgs["client_hello"])
            c_e_traffic = derive_secret(early_secret, b"c e traffic", ch_full)
            e_exp_master = derive_secret(early_secret, b"e exp master", ch_full)
            assert_eq(cid, "client_early_traffic_secret", c_e_traffic, exp)
            assert_eq(cid, "early_exporter_master_secret", e_exp_master, exp)
            early_key = hkdf_expand_label(c_e_traffic, b"key", b"", 16)
            early_iv = hkdf_expand_label(c_e_traffic, b"iv", b"", 12)
            assert_eq(cid, "early_write_key", early_key, exp)
            assert_eq(cid, "early_write_iv", early_iv, exp)

        # 3. Handshake transcript prefix (handles HelloRetryRequest synthetic message_hash)
        if "hello_retry_request" in msgs:
            ch1_hash = hashlib.sha256(from_hex(msgs["client_hello_1"])).digest()
            # RFC 8446 Section 4.4.1: message_hash(254) || 00 00 20 || Hash(ClientHello1)
            transcript = (
                bytes([254, 0, 0, 32])
                + ch1_hash
                + from_hex(msgs["hello_retry_request"])
                + from_hex(msgs["client_hello_2"])
                + from_hex(msgs["server_hello"])
            )
        else:
            transcript = from_hex(msgs["client_hello"]) + from_hex(msgs["server_hello"])

        # 4. Handshake secret + handshake traffic secrets & keys
        derived_hs = derive_secret(early_secret, b"derived", b"")
        assert_eq(cid, "derived_handshake_secret", derived_hs, exp)
        hs_secret = hkdf_extract("sha256", derived_hs, shared)
        assert_eq(cid, "handshake_secret", hs_secret, exp)

        c_hs_traffic = derive_secret(hs_secret, b"c hs traffic", transcript)
        s_hs_traffic = derive_secret(hs_secret, b"s hs traffic", transcript)
        assert_eq(cid, "client_handshake_traffic_secret", c_hs_traffic, exp)
        assert_eq(cid, "server_handshake_traffic_secret", s_hs_traffic, exp)

        s_hs_key = hkdf_expand_label(s_hs_traffic, b"key", b"", 16)
        s_hs_iv = hkdf_expand_label(s_hs_traffic, b"iv", b"", 12)
        c_hs_key = hkdf_expand_label(c_hs_traffic, b"key", b"", 16)
        c_hs_iv = hkdf_expand_label(c_hs_traffic, b"iv", b"", 12)
        assert_eq(cid, "server_handshake_key", s_hs_key, exp)
        assert_eq(cid, "server_handshake_iv", s_hs_iv, exp)
        assert_eq(cid, "client_handshake_key", c_hs_key, exp)
        assert_eq(cid, "client_handshake_iv", c_hs_iv, exp)

        # 5. Master secret
        derived_master = derive_secret(hs_secret, b"derived", b"")
        assert_eq(cid, "derived_master_secret", derived_master, exp)
        master_secret = hkdf_extract("sha256", derived_master, zero32)
        assert_eq(cid, "master_secret", master_secret, exp)

        # 6. Server flight transcript & Server Finished
        transcript += from_hex(msgs["encrypted_extensions"])
        if "certificate_request" in msgs:
            transcript += from_hex(msgs["certificate_request"])
        if "server_certificate" in msgs:
            transcript += from_hex(msgs["server_certificate"])
            transcript += from_hex(msgs["server_certificate_verify"])

        s_fin_key = hkdf_expand_label(s_hs_traffic, b"finished", b"", 32)
        s_fin_vd = hmac.new(s_fin_key, hashlib.sha256(transcript).digest(), hashlib.sha256).digest()
        assert_eq(cid, "server_finished_key", s_fin_key, exp)
        assert_eq(cid, "server_finished_verify_data", s_fin_vd, exp)

        transcript += from_hex(msgs["server_finished"])

        # 7. Application traffic secrets & keys
        c_ap_traffic = derive_secret(master_secret, b"c ap traffic", transcript)
        s_ap_traffic = derive_secret(master_secret, b"s ap traffic", transcript)
        exp_master = derive_secret(master_secret, b"exp master", transcript)
        assert_eq(cid, "client_application_traffic_secret_0", c_ap_traffic, exp)
        assert_eq(cid, "server_application_traffic_secret_0", s_ap_traffic, exp)
        assert_eq(cid, "exporter_master_secret", exp_master, exp)

        s_ap_key = hkdf_expand_label(s_ap_traffic, b"key", b"", 16)
        s_ap_iv = hkdf_expand_label(s_ap_traffic, b"iv", b"", 12)
        c_ap_key = hkdf_expand_label(c_ap_traffic, b"key", b"", 16)
        c_ap_iv = hkdf_expand_label(c_ap_traffic, b"iv", b"", 12)
        assert_eq(cid, "server_application_key", s_ap_key, exp)
        assert_eq(cid, "server_application_iv", s_ap_iv, exp)
        assert_eq(cid, "client_application_key", c_ap_key, exp)
        assert_eq(cid, "client_application_iv", c_ap_iv, exp)

        # 8. Client flight (optional EndOfEarlyData, optional ClientCert/CertVerify) & Client Finished
        if "end_of_early_data" in msgs:
            transcript += from_hex(msgs["end_of_early_data"])
        if "client_certificate" in msgs:
            transcript += from_hex(msgs["client_certificate"])
            transcript += from_hex(msgs["client_certificate_verify"])

        c_fin_key = hkdf_expand_label(c_hs_traffic, b"finished", b"", 32)
        c_fin_vd = hmac.new(c_fin_key, hashlib.sha256(transcript).digest(), hashlib.sha256).digest()
        assert_eq(cid, "client_finished_key", c_fin_key, exp)
        assert_eq(cid, "client_finished_verify_data", c_fin_vd, exp)

        transcript += from_hex(msgs["client_finished"])

        # 9. Resumption master secret + optional resumption PSK
        res_master = derive_secret(master_secret, b"res master", transcript)
        assert_eq(cid, "resumption_master_secret", res_master, exp)
        if "resumption_psk" in exp:
            ticket_nonce = from_hex(c["resumption_ticket_nonce"])
            res_psk = hkdf_expand_label(res_master, b"resumption", ticket_nonce, 32)
            assert_eq(cid, "resumption_psk", res_psk, exp)

        # 10. Decrypt every encrypted (0x17 outer type) record in the trace!
        ctype_map = {"handshake": 22, "application_data": 23, "alert": 21}
        c_early_seq = 0
        s_hs_seq = 0
        c_hs_seq = 0
        s_ap_seq = 0
        c_ap_seq = 0
        s_hs_done = False
        c_hs_done = False

        for rec in c["records"]:
            raw = from_hex(rec["complete_record"])
            payload = from_hex(rec["payload"])
            if raw[0] != 23:  # plaintext handshake (22) or change_cipher_spec (20)
                if raw[5:] != payload:
                    raise AssertionError(f"{cid}: plaintext record payload mismatch")
                continue
            sender = rec["sender"]
            kind = rec["kind"]
            exp_ctype = ctype_map[kind]
            if sender == "client" and early_key is not None and not s_hs_done:
                # 0-RTT early application data or EndOfEarlyData (both encrypted under early_write_key)
                decrypt_tls13_record(early_key, early_iv, c_early_seq, raw, payload, exp_ctype, cid)
                c_early_seq += 1
            elif sender == "client" and early_key is not None and kind == "handshake" and payload == from_hex(msgs.get("end_of_early_data", "")):
                decrypt_tls13_record(early_key, early_iv, c_early_seq, raw, payload, exp_ctype, cid)
                c_early_seq += 1
            elif sender == "server" and not s_hs_done:
                decrypt_tls13_record(s_hs_key, s_hs_iv, s_hs_seq, raw, payload, exp_ctype, cid)
                s_hs_seq += 1
                if kind == "handshake":
                    s_hs_done = True
            elif sender == "client" and not c_hs_done:
                decrypt_tls13_record(c_hs_key, c_hs_iv, c_hs_seq, raw, payload, exp_ctype, cid)
                c_hs_seq += 1
                if kind == "handshake":
                    c_hs_done = True
            elif sender == "server":
                decrypt_tls13_record(s_ap_key, s_ap_iv, s_ap_seq, raw, payload, exp_ctype, cid)
                s_ap_seq += 1
            else:
                decrypt_tls13_record(c_ap_key, c_ap_iv, c_ap_seq, raw, payload, exp_ctype, cid)
                c_ap_seq += 1

        passed += 1
    return passed, len(doc["cases"])
