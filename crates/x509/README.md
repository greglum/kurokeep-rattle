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
| `signature_algorithm(certificate)` | `specs.signature_algorithm` | `Ok(a)`: `Identifies` in [specs/WrittenAlgorithms.antt](specs/WrittenAlgorithms.antt) |
| `verify_signed_by(child, issuer_key)` | `specs.is_signed_by` | |
| `is_host_name(name)` | `specs.is_host_name` | true: `HostName` in [specs/WrittenNames.antt](specs/WrittenNames.antt) |
| `matches_dns_name(certificate, name)` | `specs.matches_dns_name` | true: `IsNamed`, in the same file |
| `matches_ip_address(certificate, address)` | `specs.matches_ip_address` | true: `IsAddressed`, in the same file |
| `parse_anchor(der)` | `specs.root_anchor` | `Ok(a)`: `IsRoot` in [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt) |
| `anchor_of(certificate)`, `bare_anchor(name, key)` | the same names in [specs/Anchors.antt](specs/Anchors.antt) | |
| `public_policy(suffixes)` | `specs.public_policy` | |
| `validate_chain(leaf, intermediates, anchors, now, server, policy)` | `specs.validate_chain` | `Ok(())`: `IsTrusted` in [specs/WrittenChain.antt](specs/WrittenChain.antt) |

There is no axiom, and no goal is open. What a signature is comes from the specifications of the `rsa`, `p256`,
`p384` and `ed25519` crates, and what DER is from the `der` crate.

**A `Certificate` is always one that was read.** Its fields are private, and so are those of `Body` and `Extensions`. They are
read with functions of the same names ([src/access.rt](src/access.rt)). Each `Certificate` carries a proof, which costs nothing
at run time, that some input is its encoding: `whole` is `(input : List ℕ) × IsWholeOf input body extensions`. The compiler
asks for that proof wherever a `Certificate` is made or changed, also inside this crate, and the functions `body` and
`extensions` hand it on to other crates. It says that there is such an input, and not which one the caller had. It says nothing
about a `Body` alone, which can be copied out of a certificate, or about an `Anchor`, which anybody can make.

## How it is used

```rust
// Host names such as `co.uk`, one for each entry of the Public Suffix List. The caller has to bring them.
let policy = public_policy(&suffixes);
let anchor = parse_anchor(root_der)?;
let leaf = parse_certificate(leaf_der)?;
let middle = vec![parse_certificate(intermediate_der)?];
let server = ServerName::Host { name: b"server.example.com" };
validate_chain(&leaf, &middle, &[anchor], seconds_since_1970, server, policy)
```

**What the caller has to bring:** the time, the anchors, the name that it wanted to reach, and the list of suffixes. The
`Policy` says what else is asked.

| Field | `public_policy(suffixes)` | What it does |
| --- | --- | --- |
| `purpose` | `LeafPurpose::Required` | the leaf has an extKeyUsage with serverAuth. `IfPresent` also takes a leaf without extKeyUsage, for private authorities. Nothing changes for the certificates above it |
| `wildcards` | `true` | `false` means that no dNSName with a `*` counts |
| `suffixes` | the caller's | `*.P` counts for nothing if `P` is in the list, without regard to case. **There is no list in this crate. An empty one means no such check:** then `*.co.uk` is for `a.co.uk` |
| `most` | 8 | how many certificates there may be, with the leaf |

The code that reads the list equals its definition, and `named-exact` in [lemmas/Matching.antt](lemmas/Matching.antt) ties
that definition to `validate_chain`. No separate theorem yet says that a wildcard whose parent is listed matches no host
name; `lemmas/Wildcards.antt` is empty. The list fails open: it must hold ASCII names (A-labels) without a trailing dot, or
an entry never matches.
Each entry is one plain host name. The Public Suffix List also has rules such as `*.ck` and `!www.ck`: an entry with a `*` or a
`!` in it does nothing here, and the caller has to work out what such a rule means for the host at hand.
`matches_dns_name` has no policy, and doesn't look at any list.

An **anchor** is a name and a key that the caller trusts, and what the certificate of the authority said about their use
(`limits`): notBefore, notAfter, whether it is for servers, pathLenConstraint, and whether it has nameConstraints.
`validate_chain` holds the anchor to these.

- `parse_anchor(der)` is for a store of roots. It takes what `parse_certificate` takes, and also version 1, version 3 without
  extensions, and an authorityKeyIdentifier or a subjectKeyIdentifier that is critical. The key still has to be of a known kind.
- `anchor_of(certificate)` takes a certificate that was read already.
- `bare_anchor(name, key)` has no limits: it is trusted at any time, and for everything (RFC 5280, section 6.1.1 (d)).

None of them checks a signature, or asks whether this is an authority. To call one is to trust it.

**The chain has to arrive in order.** Each certificate is signed by the next, up to the first one that an anchor signed.
TLS 1.3 only says that a server SHOULD send them so (RFC 8446, section 4.4.2). There is no search for another path.

**Where the path ends.** As soon as an anchor has the issuer's name of a certificate, signed it, and may be used now, the path
is complete. If there are more anchors with the same name and key, one that may be used is enough.
Nothing that comes after that certificate is looked at: not the root itself, which section 4.4.2 lets a server send or
leave out, and not a certificate for the same root from another authority. Only their number counts for `most`. The
certificate of the server is always checked, also if it is an anchor itself.

A certificate that the parser refuses has no place in `intermediates`. A caller that gets one from a server can cut the
list there and validate what comes before it: this can only make a chain fail, never pass wrongly.

## The order of the checks

`parse_certificate` gives the first error of this list.

1. `Malformed`: the outer SEQUENCE and its three parts, with an AlgorithmIdentifier that is a SEQUENCE of an OBJECT
   IDENTIFIER and at most one element.
2. `UnsupportedVersion`, and `Malformed` for the serial number and the inner AlgorithmIdentifier.
3. `AlgorithmMismatch`: the two AlgorithmIdentifiers aren't the same bytes.
4. `Malformed`: the names and the dates. `Malformed` or `UnsupportedKey`: the key. `Malformed`: the field of extensions.
5. `BadExtension`: the list, which has 1 to 64 extensions. `DuplicateExtension`. `UnknownCriticalExtension`.
6. `BadExtension`: what is inside basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints.
7. `EmptyName`: the issuer is empty, or the subject is although this is an authority or subjectAltName isn't critical.

`parse_anchor` has the same order, with the exceptions above.

`validate_chain` goes from the leaf upwards.

1. `TooLong`: there are more than `policy.most` certificates, with the leaf, and with those that aren't looked at.
2. The leaf: `NotYetValid`, `Expired`, `NameConstraints`, `LeafIsAuthority` (cA), `WrongUsage` (digitalSignature is
   missing, or keyCertSign is there), `WrongPurpose` (serverAuth, as `policy.purpose` asks), `WrongName` (with the rules of the
   policy for wildcards), `BadKey`.
3. If an anchor that may be used signed the certificate, the answer is `Ok`.
4. The next certificate: `IssuerMismatch`, `NotYetValid`, `Expired`, `NameConstraints`, `NotAuthority` (cA),
   `WrongUsage` (keyCertSign), `WrongPurpose`, `PathTooLong`. Then the signature that its key should have made on the
   certificate below: `UnknownAlgorithm`, `UnsupportedParameters`, `BadSignature`. Then step 3 for this one.
5. After the last one, why the first anchor that signed it may not be used: `AnchorNotYetValid`, `AnchorExpired`,
   `ConstrainedAnchor`, `AnchorPurpose` (extKeyUsage without serverAuth), `AnchorPathTooLong` (its pathLenConstraint). If no anchor
   signed it: `UnknownAlgorithm`, `UnsupportedParameters`, or `UntrustedRoot`.

An error says why this chain was refused first. It doesn't say that everything else was in order.

## Names

- Only subjectAltName counts. The common name is never looked at (RFC 9525, section 2).
- A host name has at most 253 bytes. It is ASCII labels with single dots between them. Each label has 1 to 63 letters,
  digits and hyphens, and no hyphen at either end (RFC 1034, section 3.5, and RFC 1123, section 2.1). The name that is
  asked for has to be one, or a wildcard would stand for a label that no host has (RFC 9525, section 6.3). An
  internationalized name has to be in its A-label form (`xn--`).
- **A dot at the end is refused,** in the name that is asked for and in the entry of the certificate. A caller that has
  `example.com.` takes the dot away first.
- A name whose last label has only digits is no host name. So `192.0.2.7` never meets a dNSName. For an address use
  `ServerName::Address` with its 4 or 16 bytes, which has to be equal to an iPAddress.
- The case of ASCII letters doesn't count.
- `*` is a wildcard only as the whole first label. It stands for exactly one label and needs two more after it:
  `*.example.com` is for `a.example.com`, and not for `example.com` or `a.b.example.com`. `*.com`, `a*.example.com`
  and `*.*.example.com` are for no host. `*.co.uk` is for `a.co.uk`, unless the policy lists `co.uk` or allows no wildcards.

## Decisions

Where the RFCs leave a choice, or this crate differs from them.

### Refused here

| What | Why |
| --- | --- |
| Names that differ in case or spaces. They are compared byte for byte | Section 7.1 asks for more. Section 4.1.2.6 has an authority encode its name in the same way in its own certificate and in what it issues, so the bytes are enough, and there are no tables |
| Versions 1 and 2, v3 without extensions, issuerUniqueID and subjectUniqueID | A certificate for a server needs a subjectAltName, and section 4.1.2.8 tells authorities to leave the identifiers out |
| A certificate with nameConstraints on the path, critical or not | They aren't implemented, and ignoring them would trust too much |
| **An anchor with nameConstraints** (`ConstrainedAnchor`) | The same. Another anchor with the same name and key and without them still counts. This refuses 8 chains of the public suite x509-limbo on purpose, whose names the constraints allow (`rfc5280::nc::permitted-dns-match` and the like) |
| Every critical extension apart from basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints | Section 4.2. In a certificate that isn't an anchor this includes a critical authorityKeyIdentifier, subjectKeyIdentifier, certificatePolicies, policyMappings, policyConstraints, inhibitAnyPolicy or TLS Feature, because nothing here acts on them |
| A leaf without extKeyUsage, with `LeafPurpose::Required` | Section 4.2.1.12 leaves it unrestricted. The CA/Browser Forum has authorities write one, and a client of the public web can ask for it |
| An anchor that isn't valid now, whose extKeyUsage has no serverAuth, or whose pathLenConstraint is too small | Section 6.1.1 (d) makes an anchor a name and a key, and section 6.2 lets a client limit it further. What the authority wrote about itself is the least that a client should hold it to. A caller that wants none of this has `bare_anchor` |
| nameConstraints that isn't a SEQUENCE of permittedSubtrees, excludedSubtrees or both; with an empty list; or with a minimum or maximum | Section 4.2.1.10. The names in it are not read further |
| In subjectAltName: an rfc822Name or a URI that isn't ASCII, a registeredID that is no OBJECT IDENTIFIER, a directoryName that is no Name, a dNSName with a control character | Section 4.2.1.6. A control character has no use in a name, and has been used to cut one short |
| In a Name: a UTF8String that isn't UTF-8, a PrintableString, NumericString or IA5String with other characters, a BMPString of odd length or with surrogates, a UniversalString whose length isn't a multiple of 4, any empty value, and the same attribute twice in one SET | Appendix A.1, X.680 section 41, and X.501 section 9.3 |
| extKeyUsage without serverAuth, in a leaf and in an authority. anyExtendedKeyUsage alone isn't enough | Section 4.2.1.12 allows a client to ask for the purpose that it needs. For an authority it is a rule of this crate, as in browsers and OpenSSL: the RFC doesn't say what the extension means there |
| A leaf with keyUsage and without digitalSignature | RFC 8446, section 4.4.2.2 |
| A leaf with cA, or with keyCertSign and without cA | The first is a rule of this crate: such a key should not run a server. For the second, section 4.2.1.9 says that keyCertSign MUST NOT be there |
| A leaf whose key no signature would be accepted under (`BadKey`) | It couldn't finish a handshake. The rules are below |
| pathLenConstraint above 127, or without cA; more than 64 extensions | No real chain needs the first. The second bounds the work of looking for duplicates |
| `BOOLEAN DEFAULT FALSE` with the FALSE written, an INTEGER that isn't in its shortest form, and all other BER | DER (X.690) |

### Accepted here

| What | Why |
| --- | --- |
| An anchor that has no cA or no keyCertSign, that isn't signed by itself, or whose key identifiers differ | The caller says that it is an authority (section 6.1.1 (d)) |
| An anchor of version 1, without extensions, or with a critical key identifier, read by `parse_anchor` | Old roots have these. Nothing here uses a key identifier, so nothing is lost by accepting a critical one |
| An attribute value of any type that the row on names above doesn't list, with any bytes, if it isn't empty: a TeletexString, a VisibleString, a GeneralString, or a type that is no string | Nobody agrees on the alphabet of TeletexString (X.680 refers to T.61, and authorities wrote Latin 1), and section 4.1.2.4 allows none of the others in a DirectoryString. Names are only compared byte for byte |
| A dNSName that is no host name, such as `_a.example` or `*` | It is kept, and matches nothing |
| otherName, x400Address and ediPartyName with any contents | They aren't read |
| An authority without authorityKeyIdentifier or subjectKeyIdentifier, or with ones that don't match | Sections 4.2.1.1 and 4.2.1.2 ask authorities to write them, to help with finding a path. The signature decides |
| An authority whose basicConstraints isn't critical | Section 4.2.1.9 tells authorities to mark it. It is read and obeyed in both cases |
| A serial number of more than 20 bytes, 0, or a negative one | Section 4.1.2.2 asks clients to handle up to 20 bytes, and to be ready for 0 and negative ones. It doesn't ask them to take longer ones. The crate takes them because it uses the number for nothing, and gives its bytes to the caller. It has to be in its shortest form |
| certificatePolicies, policyConstraints and the like that aren't critical | Section 4.2: a client may skip what it doesn't know. It does no processing of policies |
| A leaf without extKeyUsage, with `LeafPurpose::IfPresent` | Section 4.2.1.12: then it isn't restricted |
| A common name that isn't in subjectAltName | RFC 9525, section 2: the common name isn't used |
| A wildcard for a public suffix, such as `*.co.uk`, that the caller didn't list | There is no list of them here |
| An authorityInfoAccess that isn't critical and is malformed | It isn't read |
| GeneralizedTime for a year before 2050 | Section 4.1.2.5: a client has to read both forms |
| RSASSA-PSS parameters with trailerField 1 written out | RFC 4055, section 3.1, asks for it, although DER leaves a default out |

## Keys and algorithms

| Key | In the certificate | As the key of the leaf |
| --- | --- | --- |
| RSA | `rsaEncryption` with NULL | 2048 to 4096 bits, a multiple of 8; both numbers odd; the exponent from 3 to 2^32 + 1. The `rsa` crate has this rule and doesn't export it. It is written again in [src/key_policy.rt](src/key_policy.rt) and proved to be that crate's `key_accepted` |
| P-256, P-384 | `id-ecPublicKey` with the named curve, uncompressed | a point of the curve |
| Ed25519 | without parameters | a point, and not one of small order |

A key with the identifier id-RSASSA-PSS is refused (`UnsupportedKey`). A client that uses this crate must not offer the
`rsa_pss_pss_*` algorithms of TLS 1.3. The parser itself doesn't check sizes or curves. For an authority the signature
check does: nothing is accepted under a key that breaks these rules.

| Signature | Parameters |
| --- | --- |
| RSASSA-PKCS1-v1_5 with SHA-256, SHA-384 or SHA-512 | NULL, or none (RFC 4055, section 5) |
| RSASSA-PSS with the same hashes | read field by field (RFC 4055, section 3.1): the hash and the hash of MGF1 are the same, each with NULL or without; the salt is as long as the hash; trailerField is absent or 1 |
| ECDSA with SHA-256 or SHA-384, each on P-256 or P-384 | none (RFC 5758, section 3.2) |
| Ed25519, checked strictly | none (RFC 8410, section 3) |

Any mixture of the two hashes and the two curves is accepted, because RFC 5758 names no curve for a hash. Of SHA-384 on P-256
the first 32 bytes count, and SHA-256 on P-384 counts whole (FIPS 186-5, section 6.4.2, step 3). **SHA-256 on P-384 is a
choice of this crate:** section 6.1.1 of FIPS 186-5 says that a hash weaker than the curve shall not be used. Such a signature
is as strong as one on P-256 with SHA-256, which is accepted too.

A known algorithm with other parameters is `UnsupportedParameters`. ECDSA with SHA-512 and everything with SHA-1
or MD5 is unknown here.

## Not here

- **A list of public suffixes.** The caller supplies it in `Policy`, and none means no such check.
- **Name constraints processing.** An authority or an anchor that has them is refused.
- **Revocation.** No CRL, no OCSP and no short list of blocked certificates. A revoked certificate is trusted until it ends.
- **Path building.** A chain in another order is refused, and so is one with an expired certificate for which there is another way.
  A missing certificate isn't fetched.
- Policies, and certificate transparency.
- authorityKeyIdentifier and subjectKeyIdentifier are given to the caller, and not compared.

## What isn't proved

- **That the definitions are what the RFCs mean.** They were written by reading the text. The definitions to review are
  [specs/Written.antt](specs/Written.antt), [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt),
  [specs/WrittenNames.antt](specs/WrittenNames.antt), [specs/WrittenChain.antt](specs/WrittenChain.antt),
  [specs/WrittenAlgorithms.antt](specs/WrittenAlgorithms.antt), and for keys and signatures
  [specs/Keys.antt](specs/Keys.antt) and [specs/Signatures.antt](specs/Signatures.antt).
- That a signature cannot be forged.
- How long it takes. Certificates are public, so nothing here hides them from someone who measures time.

## The proof

[specs/](specs) has each rule twice: as a function that says which error comes first (`Structure`, `Directory`, `Extensions`,
`Keys`, `Algorithms`, `Names`, `Chain`), and in the `Written` files as what a certificate, an identifier, a name or a chain is.
[proofs/](proofs) shows that the code computes the functions. [lemmas/](lemmas) shows that the functions and the written
definitions agree:

- `BodySound`, `BodyWritten`, `Directory`, `Strings`, `Constraints` and `ExtensionsExact` for certificates and roots. `Apart` shows
  that no two attributes of a SET are the same, although the code only compares neighbours: DER has them in order. `Found` and `Conditions` are for the rules
  about the list of extensions: that no two are the same is said with two places in the list, and that an extension says something
  with membership.
- `Identifiers` for the AlgorithmIdentifiers, those of RSASSA-PSS included.
- `Host` and `Matching` for names. `HostName` says that there are labels, and that the last one has something else than digits.
- `ChainExact` and `Anchors` for chains. `PathLength` proves that the count from the leaf upwards, which the code does, and
  max_path_length from the anchor downwards, which section 6.1.4 (l) and (m) describes and `IsTrusted` says, refuse the same
  chains. The pathLenConstraint of the anchor takes part: max_path_length starts at it if it is less than the length of the path.

## Tests

There are 441 tests. The certificates are made by [testdata/make.py](testdata/make.py) with throwaway keys. No private
key is stored, so a stored certificate can't be signed again. `--add` reads the cases again and makes certificates only for
a new group of cases.

- [vectors/x509/certificates.json](../../vectors/x509/certificates.json): 96 chains and 123 readings, from
  [cases.py](testdata/cases.py), [policies.py](testdata/policies.py) and [fields.py](testdata/fields.py). Its four ordinary
  chains are issued by the `openssl` command, and the other certificates are written byte by byte. Each error of
  `parse_certificate` and `validate_chain` is there, but for `UnsupportedParameters` and `UnknownAlgorithm`, which are in the
  second set. `vectors/verify.py` recomputes each answer with a reader of its own. `src/tests/made_*.rt` are the same cases.
- [testdata/strict.json](testdata/strict.json): 62 chains and 95 readings more, from [strict.py](testdata/strict.py),
  for the ends of a path, anchors, times, names, keys, critical extensions and forms that aren't DER. `src/tests/strict_*.rt`
  are the same cases.
- The certificates of RFC 8448, a chain of P-384 keys from a public server at a fixed time, and tests by hand for
  identifiers, host names, wildcards, policies, anchors, strings, keys and forms of signatures.

Each chain was shown to `openssl verify -x509_strict -purpose sslserver` (OpenSSL 4.1.0). It gives the same verdict,
apart from these. In the first set:

| Test | Here | OpenSSL |
| --- | --- | --- |
| `chain_too_long` | refused | trusted: it wasn't told the limit |
| `part_of_a_label` | refused | trusted: it lets `a*.example.com` stand for `abc.example.com` |
| `encipherment_only` | refused | trusted: keyEncipherment was enough before TLS 1.3 |
| `constrained_leaf`, `constrained`, `constrained_not_critical`, `anchor_with_constraints` | refused | trusted: it reads nameConstraints |
| `no_purposes` | refused | trusted: it doesn't ask for extKeyUsage |
| `wildcard_below_a_suffix`, `wildcard_below_the_second_suffix`, `suffix_in_capitals`, `no_wildcards` | refused | trusted: it wasn't told the policy |
| `anchor_of_version_1` | **trusted** | refused: with `-x509_strict` it wants cA |
| `leaf_with_ca` | refused | trusted |
| `leaf_with_1024_bits`, `leaf_with_small_order` | refused | trusted: it doesn't judge these keys at its default security level |

In the second:

| Test | Here | OpenSSL |
| --- | --- | --- |
| `anchor_is_intermediate`, `constrained_above_the_anchor` | **trusted** | refused: it wants a self-signed anchor unless it is told `-partial_chain` |
| `constrained_anchor`, `constrained_anchor_not_critical`, `constrained_anchor_of_leaf`, `constrained_anchor_sent` | refused | trusted: it reads nameConstraints |
| `wrong_order` | refused | trusted: it looks for a path |
| `root_counts_for_the_length`, `none_allowed`, `nine_certificates` | refused | trusted: it wasn't told the limit |
| `leaf_is_authority`, `leaf_is_authority_with_usage` | refused | trusted |
| `rsa_of_1024_bits`, `rsa_modulus_zero`, `leaf_of_small_order` | refused | trusted: it doesn't judge these keys at its default security level |
| `p384_with_sha512`, `rsa_with_sha1` | refused | trusted: it knows these algorithms |
| `ecdsa_with_null` | refused | trusted: it ignores the NULL |

`python3 crates/x509/testdata/make.py made --check`, and the same with `strict`, ask the `openssl` command again, and
compare the stored cases with the Python files.
