# x509

X.509 certificates for a TLS 1.3 client: it reads a certificate, checks its signature, and decides whether a chain is
to be trusted for a server (RFC 5280, with the name rules of RFC 9525). Nothing here opens a connection, reads a file
or knows the time. The caller gives the certificates, the anchors, the time and the server.

## What it promises

Each function returns exactly what its specification says, for every input. All are total: they cannot panic and they
terminate. The column "exactly if" names a second definition, which is written like the text of the RFC, and which is
proved to say the same.

| Function | Specification | Exactly if |
| --- | --- | --- |
| `parse_certificate(der)` | `specs.certificate` | `Ok(c)`: `IsWhole` in [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt), the input is the encoding of `c` |
| `signature_algorithm(certificate)` | `specs.signature_algorithm` | |
| `verify_signed_by(child, issuer_key)` | `specs.is_signed_by` | |
| `is_host_name(name)` | `specs.is_host_name` | true: `HostName` in [specs/WrittenNames.antt](specs/WrittenNames.antt) |
| `matches_dns_name(certificate, name)` | `specs.matches_dns_name` | true: `IsNamed`, in the same file |
| `matches_ip_address(certificate, address)` | `specs.matches_ip_address` | true: `IsAddressed`, in the same file |
| `anchor_of(certificate)` | `specs.anchor_of` | |
| `validate_chain(leaf, intermediates, anchors, now, server, most)` | `specs.validate_chain` | `Ok(())`: `IsTrusted` in [specs/WrittenChain.antt](specs/WrittenChain.antt) |

There is no axiom, and no goal is open. What a signature is comes from the specifications of the `rsa`, `p256` and
`ed25519` crates, and what DER is from the `der` crate.

## How it is used

```rust
let anchor = anchor_of(&parse_certificate(root_der)?);
let leaf = parse_certificate(leaf_der)?;
let middle = vec![parse_certificate(intermediate_der)?];
let server = ServerName::Host { name: b"server.example.com" };
validate_chain(&leaf, &middle, &[anchor], seconds_since_1970, server, USUAL_LENGTH)
```

An **anchor** is a name and a key, no certificate. `anchor_of` takes both from a certificate and checks nothing: to
call it is to trust the certificate. The dates, the extensions and the signature of a root count for nothing later, as in RFC 5280,
section 6.1.1 (d).

**The chain has to arrive in order.** Each certificate is signed by the next, and the last by an anchor. TLS 1.3 only
says that a server SHOULD send them so (RFC 8446, section 4.4.2). There is no search for another path: a chain with
a certificate too many or in another order is refused, and so is one whose upper end is unknown although an anchor
signed a certificate in its middle. A root that the server sends along is allowed.

## The order of the checks

`parse_certificate` gives the first error of this list.

1. `Malformed`: the outer SEQUENCE and its three parts.
2. `UnsupportedVersion`, and `Malformed` for the serial number and the inner AlgorithmIdentifier.
3. `AlgorithmMismatch`: the two AlgorithmIdentifiers differ.
4. `Malformed`: the names and the dates. `UnsupportedKey`: the key. `Malformed`: the field of extensions.
5. `BadExtension`: the list, which has 1 to 64 extensions. `DuplicateExtension`. `UnknownCriticalExtension`.
6. `BadExtension`: what is inside basicConstraints, keyUsage, extKeyUsage and subjectAltName.

`validate_chain` goes from the leaf upwards.

1. `TooLong`: there are more than `most` certificates, with the leaf and without the anchor.
2. The leaf: `NotYetValid`, `Expired`, `NameConstraints`, `WrongUsage` (digitalSignature), `WrongPurpose` (serverAuth), `WrongName`.
3. Each certificate above: `IssuerMismatch`, `NotYetValid`, `Expired`, `NameConstraints`, `NotAuthority` (cA),
   `WrongUsage` (keyCertSign), `WrongPurpose`, `PathTooLong`. Then the signature that its key should have made on the
   certificate below: `UnknownAlgorithm`, `BadSignature`.
4. The last one: `UnknownAlgorithm`, or `UntrustedRoot` if no anchor has its issuer's name and signed it.

An error says why this chain was refused first. It doesn't say that everything else was in order.

## Names

- Only subjectAltName counts. The common name is never looked at (RFC 9525, section 2).
- A host name is ASCII labels of letters, digits and hyphens with single dots. An internationalized name has to be in its
  A-label form (`xn--`). The length of a label and the place of its hyphens aren't checked, because such a name is only
  for a certificate that has it too.
- **A dot at the end is refused,** in the name that is asked for and in the entry of the certificate. A caller that has
  `example.com.` takes the dot away first.
- A name whose last label has only digits is no host name. So `192.0.2.7` never meets a dNSName. For an address use
  `ServerName::Address` with its 4 or 16 bytes, which has to be equal to an iPAddress.
- The case of ASCII letters doesn't count.
- `*` is a wildcard only as the whole first label. It stands for exactly one label and needs two more after it:
  `*.example.com` is for `a.example.com`, and not for `example.com` or `a.b.example.com`. `*.com`, `a*.example.com`
  and `*.*.example.com` are for no host. There is no list of public suffixes: `*.co.uk` is for `a.co.uk`.

## Stricter than RFC 5280

| What is refused or different | Why |
| --- | --- |
| Names are compared byte for byte. Section 7.1 also ignores case and spaces | One rule without tables. An authority copies its own name into what it issues |
| Versions 1 and 2, v3 without extensions, issuerUniqueID and subjectUniqueID | A certificate for a server needs a subjectAltName, and section 4.1.2.8 tells authorities to leave the identifiers out |
| A certificate with nameConstraints, critical or not | They aren't implemented, and ignoring them would trust too much |
| Critical certificatePolicies, policyMappings, policyConstraints and inhibitAnyPolicy | The same: they are unknown critical extensions here. When they aren't critical, they are skipped |
| extKeyUsage of an authority, if it is there, has to hold serverAuth or anyExtendedKeyUsage | What browsers do. The RFC leaves it open |
| anyExtendedKeyUsage alone doesn't make a leaf one for servers | Section 4.2.1.12 allows a client to ask for the one it needs |
| A leaf with keyUsage and without digitalSignature | RFC 8446, section 4.4.2.2 |
| pathLenConstraint above 127, or without cA; more than 64 extensions | No real chain needs the first. The second bounds the work of looking for duplicates |
| `BOOLEAN DEFAULT FALSE` with the FALSE written, an INTEGER that isn't in its shortest form, and all other BER | DER (X.690) |

A **serial number** is kept as the bytes of its INTEGER. It is refused if it isn't in its shortest form. A negative
one, or one of more than 20 bytes, is not refused: section 4.1.2.2 asks clients to handle them.

A key is an RSA key with `rsaEncryption` and NULL, an uncompressed point of P-256, or an Ed25519 key. The parser
doesn't check the size of an RSA key or that a point is on the curve. The signature check does, in the `rsa` and `p256` crates.
The signature algorithms are RSASSA-PKCS1-v1_5 and RSASSA-PSS with SHA-256, SHA-384 and SHA-512 (for PSS with MGF1 over the same hash and a
salt as long as it), ECDSA on P-256 with SHA-256, and Ed25519. For Ed25519 it is the strict check, which also refuses keys of small order.

## What it doesn't do

- **Revocation.** No CRL, no OCSP and no short list of blocked certificates. A revoked certificate is trusted until it ends.
- **ECDSA with SHA-384, and P-384.** This is the open item that matters most. Public authorities have roots and
  intermediates with P-384 keys, such as ISRG Root X2 with Let's Encrypt's E-series, and the ECC chains of DigiCert, Google Trust
  Services (GTS Root R4) and Sectigo. A chain is refused (`UnsupportedKey`, `UnknownAlgorithm`) if one key in it, that of
  the anchor included, is on P-384. The `p384` crate has what is missing. It isn't used here yet.
- Name constraints, policies, and certificate transparency.
- Building a path, cross-signed roots included, and fetching a certificate that is missing.
- authorityKeyIdentifier and subjectKeyIdentifier are given to the caller, and not compared. The signature decides.

## What isn't proved

- **That the definitions are what the RFCs mean.** They were written by reading the text. The definitions to review are
  [specs/Written.antt](specs/Written.antt), [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt),
  [specs/WrittenNames.antt](specs/WrittenNames.antt), [specs/WrittenChain.antt](specs/WrittenChain.antt), and for
  signatures [specs/Algorithms.antt](specs/Algorithms.antt) and [specs/Signatures.antt](specs/Signatures.antt).
- That a signature cannot be forged.
- How long it takes. Certificates are public, so nothing here hides them from someone who measures time.

## The proof

[specs/](specs) has each rule twice: as a function that says which error comes first (`Structure`, `Extensions`,
`Names`, `Chain`), and in the `Written` files as what a certificate or a chain is. [proofs/](proofs) shows that the code computes the
functions. [lemmas/](lemmas) shows that the functions and the written definitions agree: `BodySound`, `BodyWritten` and
`ExtensionsExact` for certificates, `Host` and `Matching` for names, `ChainExact` for chains. The identifiers in
[specs/Algorithms.antt](specs/Algorithms.antt) are proved to be the encodings of the structures in the RFCs (`Identifiers`).

## Tests

[vectors/x509/certificates.json](../../vectors/x509/certificates.json) has 62 chains and 36 single certificates, made
by [testdata/make.py](testdata/make.py) with throwaway keys. No private key is stored. The four ordinary chains are issued by the
`openssl` command, and the other certificates are written byte by byte. `src/tests/made_*.rt` is generated from the same data, and
`vectors/verify.py` recomputes each answer with a reader of its own. There are also the certificates of RFC 8448, and the
identifiers that OpenSSL writes.

Each chain was shown to `openssl verify -x509_strict -purpose sslserver` (OpenSSL 4.1.0). It gives the same verdict,
apart from these:

| Test | Here | OpenSSL |
| --- | --- | --- |
| `chain_too_long` | refused | trusted: it wasn't told the limit |
| `part_of_a_label` | refused | trusted: it lets `a*.example.com` stand for `abc.example.com` |
| `encipherment_only` | refused | trusted: keyEncipherment was enough before TLS 1.3 |
| `constrained_leaf`, `constrained`, `constrained_not_critical` | refused | trusted: it reads nameConstraints |
| `ecdsa_with_sha384` | refused | trusted |
| `authority_for_any` | **trusted** | refused: it wants serverAuth itself in an authority |

`python3 crates/x509/testdata/make.py --check` asks the `openssl` command again.
