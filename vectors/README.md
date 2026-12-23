# Published Test Vectors

Published test vectors for the cryptography, TLS 1.3, X.509, encoding, PostgreSQL wire (SCRAM-SHA-256), HTTP/1.1, and JSON crates. Every vector was extracted directly from its primary published source (RFC text at `rfc-editor.org`, NIST CSRC publications and CAVP archives, `C2SP/wycheproof`, or `nst/JSONTestSuite`), with two exceptions: `computed-len65` in `hash/sha256-extra.json` is not published. Its digest was computed with two separate implementations, which its `source` names. `x509/certificates.json` was generated for this repository, as its `note` says, and `x509/fields.json` holds what `cryptography` reads from its certificates.

## Schema

### Standard files (`vectors/<area>/<name>.json`)

Every non-Wycheproof file uses one uniform JSON schema:

```json
{
  "source": "<document and section>",
  "url": "<primary source URL>",
  "retrieved": "YYYY-MM-DD",
  "license": "<redistribution license>",
  "cases": [
    {
      "id": "<unique case identifier>",
      "<input_field>": "<lowercase hex string>",
      "expect": "<expected lowercase hex string, boolean/object, or accept/reject>"
    }
  ]
}
```

Rules enforced by `vectors/verify.py`:

- Byte inputs are lowercase even-length hex strings (`^[0-9a-f]*$`). Integer parameters (such as iteration counts, key sizes, or salt lengths) and algorithm identifiers are JSON integers or strings.
- A hash case may have an integer `repeat`: the message is then `msg` written that many times.
- A file may have a `note`, and a case its own `source` where it differs from the file's.
- Each JSON file is kept under 2 MB.
- Every vector file is recorded in `MANIFEST.sha256`.

### Project Wycheproof files (`vectors/wycheproof/*.json`)

Files under `vectors/wycheproof/` are copied unmodified from `testvectors_v1/` of `https://github.com/C2SP/wycheproof`:

- Upstream commit: `cb2308fa39a7451e03405ef4796d62dc9924d82d` (2026-12-14)
- Retrieved: `2026-12-19`
- License: `Apache-2.0` (see `vectors/wycheproof/LICENSE` and `vectors/wycheproof/PROVENANCE.md`)

## Verification

Run the independent verification script from the repository root:

```sh
python3 vectors/verify.py             # recompute and verify every file
python3 vectors/verify.py --manifest  # check SHA-256 of every vector file
```

`verify.py` is the CLI entry point for argument parsing, dispatch, and the summary report. The checkers live in `vectors/verifiers/`:

- `common.py`: shared hex, schema, hash/HKDF, virtualenv, and `MANIFEST.sha256` helpers
- `hashes.py`: SHA-2, HMAC, HKDF, PBKDF2, Base16, Base64, and SCRAM-SHA-256
- `aead.py`: ChaCha20, Poly1305 and its key generation, ChaCha20-Poly1305, AES block, and AES-GCM
- `curves.py`: X25519, P-256 and P-384 ECDH and ECDSA, and Ed25519
- `rsa.py`: RSA PKCS#1 v1.5 and RSASSA-PSS
- `tls13.py`: RFC 8448 TLS 1.3 key schedule and record decryption traces
- `x509.py`: certificates and chains, with its own rules: names, wildcards and suffixes, dates, usages, path lengths, keys that no signature is accepted under, how many signatures may be checked, and the limits of a trust anchor
- `x509_constraints.py`: name constraints, written from RFC 5280
- `x509_read.py`: its own DER reader, and what the fields of a certificate may hold
- `x509_suite.py`: the fields that `cryptography` reads, and the verdicts of its path verifier on x509-limbo
- `shapes.py`: schema and hex-input validation for protocol shape lists
- `wycheproof.py`: Project Wycheproof test vector suites

The harness uses `hashlib`, `hmac`, and `base64` from the Python standard library where sufficient, and otherwise the `cryptography` package, only in the version pinned in `common.py` (51.0.1). An interpreter that has another version is not used: the script installs the pinned one in its own virtualenv (`$TMPDIR/kurokeep-rattle-vectors-venv-51.0.1`). Nothing is installed globally.

A Wycheproof key agreement case marked `acceptable` may be accepted or refused, but a secret that is computed must equal the published one. An `invalid` one must be refused.

Protocol shape lists (every file under `http1/`, `json/rfc8259.json`, `json/jsontestsuite.json`) define accept/reject parser rules rather than recomputable cryptographic outputs. They are schema-checked and explicitly listed as `not machine-verified` in both this table and `verify.py` output.

## Corpus Table

Total: 70 JSON files, 10,629 cases (10,016 machine-verified, 539 not machine-verified, and 74 on which only the suite gives the expected result).

The `x509/limbo-*.json` files come from [C2SP/x509-limbo](https://github.com/C2SP/x509-limbo) (Apache-2.0), commit `815c1fbd1e84768bfb7d4b830f358a3e234a0901`, `limbo.json` with SHA-256 `5251fb2c621b3d3e46fb2ed618ee4a93097751479eb2d234306d487d99fac540`, retrieved 2026-12-22, written by `tools/vectors/limbo_convert.py`. The suite has 9,810 cases. The files hold 420 of them; the other 9,390 are cases of its `bettertls` part with name constraints. Their certificates are too large to keep here, so only their numbers are (`left_out`). `tools/vectors/run.py --limbo` runs them from a download of `limbo.json`. `expect` is the suite's result and `cryptography` that of the path verifier of the pinned version, which `verify.py` recomputes. The count shown for such a file is of the cases where the two agree.

NIST PKITS (`https://csrc.nist.gov/CSRC/media/Projects/PKI-Testing/documents/PKITS_data.zip`, SHA-256 `592f66030d2eff80fced7ad022e197d96b7ee4ccce7da9df9c9b2007b1665665`) is not here: 21 of its 223 end certificates have a subjectAltName, so `validate_chain`, which needs a server name, could not be asked about the rest.

The P-384 files were retrieved on 2026-12-22, the Wycheproof ones at the upstream commit above; `wycheproof/PROVENANCE.md` gives the date of the earlier copies only. `ec/p384-ecdsa-verify.json` leaves out the 30 records of `SigVer.rsp` for P-384 with SHA-1 and SHA-224.

`rsa/rsa-pkcs1v15-verify.json` leaves out two records of `SigVer15_186-3.rsp` (`2048-sha256-3` and `2048-sha512-51`, both expected invalid). NIST publishes each `Msg` with 255 hex digits, so it is no byte string, and neither signature decodes to a form that would show which digit is missing. The other case ids keep their numbers.

| File | Source | License | Cases | Verification |
| --- | --- | --- | ---: | --- |
| `aead/chacha20-poly1305.json` | RFC 8439 Section 2.8.2 and Appendix A.5 (AEAD_CHACHA20_POLY1305) | BSD-2-Clause (IETF TLP / BCP 78) | 2 | machine-verified |
| `aead/chacha20.json` | RFC 8439 Sections 2.3.2, 2.4.2, and Appendix A.2 (ChaCha20) | BSD-2-Clause (IETF TLP / BCP 78) | 5 | machine-verified |
| `aead/poly1305-keygen.json` | RFC 8439 Section 2.6.2 (Poly1305 key generation) | BSD-2-Clause (IETF TLP / BCP 78) | 1 | machine-verified |
| `aead/poly1305.json` | RFC 8439 Section 2.5.2 and Appendix A.3 (Poly1305) | BSD-2-Clause (IETF TLP / BCP 78) | 12 | machine-verified |
| `aes/aes-gcm.json` | NIST SP 800-38D Example Values (`AES_GCM.pdf`) and NIST CAVP GCM (`gcmDecrypt128.rsp`, `gcmDecrypt256.rsp`) | Public Domain (17 U.S.C. 105) | 112 | machine-verified |
| `aes/aes128-block.json` | FIPS 197 Appendix B, NIST SP 800-38A (`AES_ECB.pdf`), and NIST CAVP `KAT_AES` (`ECBGFSbox128.rsp`, `ECBKeySbox128.rsp`) | Public Domain (17 U.S.C. 105) | 33 | machine-verified |
| `aes/aes256-block.json` | FIPS 197 / NIST SP 800-38A (`AES_ECB.pdf`) and NIST CAVP `KAT_AES` (`ECBGFSbox256.rsp`, `ECBKeySbox256.rsp`) | Public Domain (17 U.S.C. 105) | 25 | machine-verified |
| `dh/x25519.json` | RFC 7748 Sections 5.2 and 6.1 (X25519 vectors, iterated 1 and 1,000 rounds, DH exchange) | BSD-2-Clause (IETF TLP / BCP 78) | 8 | machine-verified |
| `ec/p256-ecdh.json` | NIST SP 800-56A Section 5.7.1.2 / NIST CAVP ECC CDH (`KAS_ECC_CDH_PrimitiveTest.txt`, `[P-256]`) | Public Domain (17 U.S.C. 105) | 25 | machine-verified |
| `ec/p256-ecdsa-verify.json` | FIPS 186-4 / NIST CAVP ECDSA (`SigVer.rsp`, P-256 with SHA-256/384/512) | Public Domain (17 U.S.C. 105) | 45 | machine-verified |
| `ec/p384-ecdh.json` | NIST SP 800-56A Section 5.7.1.2 / NIST CAVP ECC CDH (`KAS_ECC_CDH_PrimitiveTest.txt`, `[P-384]`) | Public Domain (17 U.S.C. 105) | 25 | machine-verified |
| `ec/p384-ecdsa-rfc6979.json` | RFC 6979 Appendix A.2.6 (deterministic ECDSA on P-384, as verify cases) | BSD-2-Clause (IETF TLP / BCP 78) | 10 | machine-verified |
| `ec/p384-ecdsa-verify.json` | FIPS 186-4 / NIST CAVP ECDSA (`SigVer.rsp`, P-384 with SHA-256/384/512) | Public Domain (17 U.S.C. 105) | 45 | machine-verified |
| `encoding/base16.json` | RFC 4648 Section 10 (Base16 Test Vectors, uppercase as published) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `encoding/base64.json` | RFC 4648 Section 10 (Base64 Test Vectors) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `hash/sha256-extra.json` | FIPS 180-2 Appendix B.3 (one million `a`), and one computed 65-byte case | Public Domain (17 U.S.C. 105) | 2 | machine-verified |
| `hash/sha256.json` | FIPS 180-4 / NIST Example Values (`SHA256.pdf`, `SHA2_Additional.pdf`) and NIST CAVP `SHA256ShortMsg.rsp` | Public Domain (17 U.S.C. 105) | 76 | machine-verified |
| `hash/sha384.json` | FIPS 180-4 / NIST Example Values (`SHA384.pdf`, `SHA2_Additional.pdf`) and NIST CAVP `SHA384ShortMsg.rsp` | Public Domain (17 U.S.C. 105) | 139 | machine-verified |
| `hash/sha512.json` | FIPS 180-4 / NIST Example Values (`SHA512.pdf`, `SHA2_Additional.pdf`) and NIST CAVP `SHA512ShortMsg.rsp` | Public Domain (17 U.S.C. 105) | 139 | machine-verified |
| `hmac/hmac-sha256.json` | RFC 4231 Section 4 (Test Cases 1-7, HMAC-SHA-256) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `hmac/hmac-sha384.json` | RFC 4231 Section 4 (Test Cases 1-7, HMAC-SHA-384) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `hmac/hmac-sha512.json` | RFC 4231 Section 4 (Test Cases 1-7, HMAC-SHA-512) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `http1/chunked.json` | RFC 9112 Section 7.1 (HTTP/1.1 Chunked Transfer Coding grammar and decoding rules) | BSD-2-Clause (IETF TLP / BCP 78) | 16 | not machine-verified |
| `http1/smuggling.json` | RFC 9112 Sections 2.2, 5.1, 5.2, 6.1, 6.3, and 11.2 (HTTP/1.1 Message Framing and Request Smuggling Rules) | BSD-2-Clause (IETF TLP / BCP 78) | 21 | not machine-verified |
| `http1/chunk-lines.json` | Rules of RFC 9112 Sections 2.2, 7.1 and 7.1.1 and RFC 9110 Section 5.6 (chunk lines) | BSD-2-Clause (IETF Trust Legal Provisions / BCP 78) | 31 | not machine-verified |
| `http1/request-targets.json` | Rules of RFC 9112 Section 3.2, RFC 9110 Sections 4 and 9, and RFC 3986 Sections 2 and 3 (Host values and request targets) | BSD-2-Clause (IETF Trust Legal Provisions / BCP 78) | 47 | not machine-verified |
| `http1/requests.json` | Rules of RFC 9112 Sections 2, 3.2, 5, 6 and 7, RFC 9110 Sections 5 and 8, RFC 3986 Section 3.2 and RFC 6874 Section 2 (request fields and framing) | BSD-2-Clause (IETF Trust Legal Provisions / BCP 78) | 49 | not machine-verified |
| `http1/responses.json` | Rules of RFC 9112 Sections 2, 4 and 6 and RFC 9110 Section 15 (response heads) | BSD-2-Clause (IETF Trust Legal Provisions / BCP 78) | 37 | not machine-verified |
| `http1/trailers.json` | Rules of RFC 9112 Sections 2.2, 5 and 7.1.2 and RFC 9110 Section 6.5.1 (trailer sections) | BSD-2-Clause (IETF Trust Legal Provisions / BCP 78) | 27 | not machine-verified |
| `json/jsontestsuite.json` | JSONTestSuite `test_parsing` (`y_*` accept and `n_*` reject cases, commit `1ef36fa0`) | MIT (`json/LICENSE-JSONTestSuite`) | 283 | not machine-verified |
| `json/rfc8259.json` | RFC 8259 Sections 2-8 and 13 (JSON examples and grammar edge cases) | BSD-2-Clause (IETF TLP / BCP 78) | 28 | not machine-verified |
| `kdf/hkdf.json` | RFC 5869 Appendix A (Test Cases 1-7) | BSD-2-Clause (IETF TLP / BCP 78) | 7 | machine-verified |
| `kdf/pbkdf2-hmac-sha256.json` | RFC 7914 Section 11 (Test Vectors for PBKDF2 with HMAC-SHA-256) | BSD-2-Clause (IETF TLP / BCP 78) | 2 | machine-verified |
| `pgwire/scram-sha256.json` | RFC 7677 Section 3 (SCRAM-SHA-256 Authentication Exchange Example) | BSD-2-Clause (IETF TLP / BCP 78) | 1 | machine-verified |
| `rsa/rsa-pkcs1v15-verify.json` | FIPS 186-3 / NIST CAVP RSA PKCS#1 v1.5 (`SigVer15_186-3.rsp`, 2048/3072-bit, SHA-256/384/512) | Public Domain (17 U.S.C. 105) | 106 | machine-verified |
| `rsa/rsa-pss-verify.json` | FIPS 186-3 / NIST CAVP RSASSA-PSS (`SigVerPSS_186-3.rsp`, 2048/3072-bit, SHA-256/384/512) | Public Domain (17 U.S.C. 105) | 108 | machine-verified |
| `sig/ed25519.json` | RFC 8032 Section 7.1 (Test Vectors for Ed25519) | BSD-2-Clause (IETF TLP / BCP 78) | 5 | machine-verified |
| `tls13/rfc8448.json` | RFC 8448 Sections 3-7 (all 5 TLS 1.3 traces with every intermediate secret as its own field) | BSD-2-Clause (IETF TLP / BCP 78) | 5 | machine-verified |
| `x509/certificates.json` | Generated, throwaway keys: four chains issued by the `openssl` command, and certificates written by `crates/x509/testdata/make.py` (RFC 5280 and RFC 9525). The private keys were deleted. The file is not published by anyone | The license of this repository | 465 | machine-verified |
| `x509/fields.json` | The fields of certificates of `certificates.json`, as `cryptography` reads them, and what they say as trust anchors. Written by `tools/vectors/limbo_convert.py --fields vectors/x509` | The license of this repository | 196 | machine-verified |
| `x509/limbo-bettertls.json` | C2SP/x509-limbo, `bettertls` cases (commit `815c1fbd`) | Apache-2.0 | 182 | 182 machine-verified |
| `x509/limbo-other.json` | C2SP/x509-limbo, `webpki`, `pathlen`, `pathological`, `cve`, `online` cases (commit `815c1fbd`) | Apache-2.0 | 98 | 71 machine-verified |
| `x509/limbo-rfc5280.json` | C2SP/x509-limbo, `rfc5280`, `rfc9881`, `invalid` cases (commit `815c1fbd`) | Apache-2.0 | 140 | 93 machine-verified |
| `wycheproof/aes_gcm_test.json` | C2SP/wycheproof (`testvectors_v1/aes_gcm_test.json`, commit `cb2308fa`) | Apache-2.0 | 316 | machine-verified |
| `wycheproof/chacha20_poly1305_test.json` | C2SP/wycheproof (`testvectors_v1/chacha20_poly1305_test.json`, commit `cb2308fa`) | Apache-2.0 | 325 | machine-verified |
| `wycheproof/ecdh_secp256r1_ecpoint_test.json` | C2SP/wycheproof (`testvectors_v1/ecdh_secp256r1_ecpoint_test.json`, commit `cb2308fa`) | Apache-2.0 | 355 | machine-verified |
| `wycheproof/ecdh_secp256r1_test.json` | C2SP/wycheproof (`testvectors_v1/ecdh_secp256r1_test.json`, commit `cb2308fa`) | Apache-2.0 | 612 | machine-verified |
| `wycheproof/ecdh_secp384r1_ecpoint_test.json` | C2SP/wycheproof (`testvectors_v1/ecdh_secp384r1_ecpoint_test.json`, commit `cb2308fa`) | Apache-2.0 | 790 | machine-verified |
| `wycheproof/ecdh_secp384r1_test.json` | C2SP/wycheproof (`testvectors_v1/ecdh_secp384r1_test.json`, commit `cb2308fa`) | Apache-2.0 | 1047 | machine-verified |
| `wycheproof/ecdsa_secp256r1_sha256_p1363_test.json` | C2SP/wycheproof (`testvectors_v1/ecdsa_secp256r1_sha256_p1363_test.json`, commit `cb2308fa`) | Apache-2.0 | 262 | machine-verified |
| `wycheproof/ecdsa_secp256r1_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/ecdsa_secp256r1_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 484 | machine-verified |
| `wycheproof/ecdsa_secp384r1_sha384_p1363_test.json` | C2SP/wycheproof (`testvectors_v1/ecdsa_secp384r1_sha384_p1363_test.json`, commit `cb2308fa`) | Apache-2.0 | 280 | machine-verified |
| `wycheproof/ecdsa_secp384r1_sha384_test.json` | C2SP/wycheproof (`testvectors_v1/ecdsa_secp384r1_sha384_test.json`, commit `cb2308fa`) | Apache-2.0 | 504 | machine-verified |
| `wycheproof/ed25519_test.json` | C2SP/wycheproof (`testvectors_v1/ed25519_test.json`, commit `cb2308fa`) | Apache-2.0 | 210 | machine-verified |
| `wycheproof/hkdf_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/hkdf_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 86 | machine-verified |
| `wycheproof/hkdf_sha384_test.json` | C2SP/wycheproof (`testvectors_v1/hkdf_sha384_test.json`, commit `cb2308fa`) | Apache-2.0 | 83 | machine-verified |
| `wycheproof/hkdf_sha512_test.json` | C2SP/wycheproof (`testvectors_v1/hkdf_sha512_test.json`, commit `cb2308fa`) | Apache-2.0 | 83 | machine-verified |
| `wycheproof/hmac_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/hmac_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 174 | machine-verified |
| `wycheproof/hmac_sha384_test.json` | C2SP/wycheproof (`testvectors_v1/hmac_sha384_test.json`, commit `cb2308fa`) | Apache-2.0 | 174 | machine-verified |
| `wycheproof/hmac_sha512_test.json` | C2SP/wycheproof (`testvectors_v1/hmac_sha512_test.json`, commit `cb2308fa`) | Apache-2.0 | 174 | machine-verified |
| `wycheproof/pbkdf2_hmacsha256_test.json` | C2SP/wycheproof (`testvectors_v1/pbkdf2_hmacsha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 60 | machine-verified |
| `wycheproof/rsa_pss_2048_sha256_mgf1_32_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_pss_2048_sha256_mgf1_32_test.json`, commit `cb2308fa`) | Apache-2.0 | 108 | machine-verified |
| `wycheproof/rsa_pss_2048_sha384_mgf1_48_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_pss_2048_sha384_mgf1_48_test.json`, commit `cb2308fa`) | Apache-2.0 | 141 | machine-verified |
| `wycheproof/rsa_pss_3072_sha256_mgf1_32_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_pss_3072_sha256_mgf1_32_test.json`, commit `cb2308fa`) | Apache-2.0 | 108 | machine-verified |
| `wycheproof/rsa_pss_4096_sha256_mgf1_32_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_pss_4096_sha256_mgf1_32_test.json`, commit `cb2308fa`) | Apache-2.0 | 108 | machine-verified |
| `wycheproof/rsa_signature_2048_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_signature_2048_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 259 | machine-verified |
| `wycheproof/rsa_signature_2048_sha384_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_signature_2048_sha384_test.json`, commit `cb2308fa`) | Apache-2.0 | 258 | machine-verified |
| `wycheproof/rsa_signature_3072_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_signature_3072_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 259 | machine-verified |
| `wycheproof/rsa_signature_4096_sha256_test.json` | C2SP/wycheproof (`testvectors_v1/rsa_signature_4096_sha256_test.json`, commit `cb2308fa`) | Apache-2.0 | 258 | machine-verified |
| `wycheproof/x25519_test.json` | C2SP/wycheproof (`testvectors_v1/x25519_test.json`, commit `cb2308fa`) | Apache-2.0 | 518 | machine-verified |
