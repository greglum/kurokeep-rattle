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
| `anchor_of(certificate)` | `specs.anchor_of` in [specs/Anchors.antt](specs/Anchors.antt) | `Ok(a)`: `MayAnchor` holds, and `a` is what the certificate says |
| `bare_anchor(name, key)` | `specs.bare_anchor` | |
| `suffix_rules(rules)` | `specs.suffix_rules` | `Some(r)`: `AreRules` in [specs/WrittenNames.antt](specs/WrittenNames.antt), and `r` has these rules |
| `public_policy(suffixes)`, `private_policy(suffixes)` | the same names in [specs/Chain.antt](specs/Chain.antt) | |
| `validate_chain(leaf, intermediates, anchors, now, server, policy)` | `specs.validate_chain` | `Ok(())`: `IsTrusted` in [specs/WrittenChain.antt](specs/WrittenChain.antt) |

There is no axiom, and no goal is open. What a signature is comes from the specifications of the `rsa`, `p256`,
`p384` and `ed25519` crates, and what DER is from the `der` crate.

**A `Certificate` is always one that was read.** Its fields are private, and so are those of `Body` and `Extensions`. They are
read with functions of the same names ([src/access.rt](src/access.rt)). Each `Certificate` carries a proof, which costs nothing
at run time, that some input is its encoding: `whole` is `(input : List ℕ) × IsWholeOf input body extensions`. The compiler
asks for that proof wherever a `Certificate` is made or changed, also inside this crate, and the functions `body` and
`extensions` hand it on to other crates. It says that there is such an input, and not which one the caller had. It says nothing
about a `Body` alone, which can be copied out of a certificate. An `Anchor` has private fields too: it comes from a certificate,
with what that says about its use, or from `bare_anchor`.

## How it is used

```rust
// The Public Suffix List, one rule for each entry. The caller has to bring it. `None` means that it isn't right.
let rules: [&[u8]; 3] = [b"co.uk", b"*.ck", b"!www.ck"];
let policy = public_policy(suffix_rules(&rules)?);
let anchor = parse_anchor(root_der)?;
let leaf = parse_certificate(leaf_der)?;
let middle = vec![parse_certificate(intermediate_der)?];
let server = ServerName::Host { name: b"server.example.com" };
validate_chain(&leaf, &middle, &[anchor], seconds_since_1970, server, policy)
```

**What the caller has to bring:** the time, the anchors, the name that it wanted to reach, and the list of suffixes. The
`Policy` says what else is asked.

| Field | `public_policy` | `private_policy` | What it does |
| --- | --- | --- | --- |
| `purpose` | `Required` | `IfPresent` | `LeafPurpose::Required`: the leaf has an extKeyUsage with serverAuth. `IfPresent` also takes a leaf without extKeyUsage. Nothing changes for the certificates above it |
| `wildcards` | `true` | `true` | `false` means that no dNSName with a `*` counts |
| `suffixes` | the caller's | the caller's | `*.P` counts for nothing if `P` is a public suffix. **There is no list in this crate. An empty one means no such check:** then `*.co.uk` is for `a.co.uk` |
| `max_lifetime` | 398 days | `None` | how many seconds the leaf may be valid, with both ends |
| `most` | 8 | 8 | how many certificates there may be, with the leaf |
| `work` | 250,000 | 250,000 | the largest number of names times subtrees, see "Name constraints" |

**Public suffixes.** `suffix_rules` takes the rules of the Public Suffix List as they are written there: a name (`co.uk`), `*.` and a
name (`*.ck`), or `!` and a name (`!www.ck`). A name is in lower case, in its A-label form and without a dot at the end. For anything
else the answer is `None`, so that a rule can't silently do nothing. A `Policy` takes only checked rules. The parent of a
wildcard is a public suffix by the algorithm of the list: an exception counts before every other rule, and then the rule with
the most labels. If no rule matches, the last label is the suffix, so `example.com` is none without a rule for it.
The algorithm is in [specs/WrittenNames.antt](specs/WrittenNames.antt), written from memory of the list's page.
[lemmas/Wildcards.antt](lemmas/Wildcards.antt) proves for every list:

- [`wildcard-below-suffix`](lemmas/Wildcards.antt#L53) and [`suffixes-only`](lemmas/Wildcards.antt#L62): a wildcard right below a public suffix is for no host name, in any case of letters.
- [`no-rules`](lemmas/Wildcards.antt#L98): without rules the answer is that of `matches_dns_name`, which has no policy and looks at no list.
- [`exception-rule`](lemmas/Wildcards.antt#L123): the name of an exception is no public suffix.
- [`star-rule`](lemmas/Wildcards.antt#L133): `*.x` makes each name that is one label and `x` a public suffix, unless there is an exception.

An **anchor** is a name and a key that the caller trusts, and what the certificate of the authority said about their use
(`limits`): notBefore, notAfter, whether it is for servers, pathLenConstraint, and the bytes of nameConstraints.
`validate_chain` holds the anchor to these. The two dates are seconds since the start of the year 0: `UNIX_EPOCH` less is the time
that `now` counts in.

- `parse_anchor(der)` is for a store of roots. It takes what `parse_certificate` takes, and also version 1, version 3 without
  extensions, and an authorityKeyIdentifier or a subjectKeyIdentifier that is critical. The key still has to be of a known kind.
- `anchor_of(certificate)` takes a certificate that was read already.
- `bare_anchor(name, key)` has no limits: it is trusted at any time, and for everything (RFC 5280, section 6.1.1 (d)).

The first two refuse a certificate that says it isn't one of an authority (`AnchorNotAuthority`): its basicConstraints has no cA, or
its keyUsage has no keyCertSign. One that says nothing about it is taken. None of the three checks a signature. To call one is to
trust it.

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
5. `BadExtension`: the list, which has 1 to 64 extensions. `DuplicateExtension`. `UnknownCriticalExtension`. `NotCritical`:
   policyConstraints that isn't.
6. `BadExtension`: what is inside basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints.
7. `EmptyName`: the issuer is empty, or the subject is although this is an authority or subjectAltName isn't critical.

`parse_anchor` has the same order, with the exceptions above. `BadExtension` is also for a critical key identifier that can't be read,
and `AnchorNotAuthority` is last.

`validate_chain` goes from the leaf upwards.

1. `TooLong`: there are more than `policy.most` certificates, with the leaf, and with those that aren't looked at.
   `TooMuchWork`: they have too many names and subtrees.
2. The leaf: `NotYetValid`, `Expired`, `LifetimeTooLong`, `NameConstraints`, `LeafIsAuthority` (cA), `WrongUsage` (digitalSignature is
   missing, or keyCertSign is there), `WrongPurpose` (serverAuth, as `policy.purpose` asks), `WrongName` (with the rules of the
   policy for wildcards), `BadKey`.
3. If an anchor that may be used signed the certificate, the answer is `Ok`.
4. The next certificate: `IssuerMismatch`, `NotYetValid`, `Expired`, `NotAuthority` (cA),
   `WrongUsage` (keyCertSign), `WrongPurpose`, `PathTooLong`. Then its nameConstraints for all the certificates below:
   `UnsupportedConstraints`, `ForbiddenName`. Then the signature that its key should have made on the
   certificate below: `UnknownAlgorithm`, `UnsupportedParameters`, `BadSignature`. Then step 3 for this one.
5. After the last one, why the first anchor that signed it may not be used: `AnchorNotYetValid`, `AnchorExpired`,
   `AnchorPurpose` (extKeyUsage without serverAuth), `AnchorPathTooLong` (its pathLenConstraint), and for its nameConstraints
   `TooMuchWork`, `UnsupportedConstraints`, `ForbiddenName`. If no anchor signed it: `UnknownAlgorithm`, `UnsupportedParameters`, or `UntrustedRoot`.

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

## Name constraints

nameConstraints (RFC 5280, section 4.2.1.10) of an intermediate certificate or of a trust anchor say which names the certificates
below may have. Here they count for every dNSName and iPAddress in subjectAltName of each certificate below, the leaf and the ones
between, whether the extension is critical or not. A self-issued certificate is passed over, unless it is the leaf
(section 6.1.3 (b) and (c)). The constraints of each certificate are asked about on their own, so permitted subtrees are intersected and excluded
ones add up (section 6.1.4 (g)). The definition is `Respects` in [specs/WrittenAllowed.antt](specs/WrittenAllowed.antt).

- **What is excluded counts first.** A name is refused if an excluded subtree has it, whatever is permitted. If there are
  permitted subtrees of a form, one of them has to hold each name of that form.
- **dNSName.** A subtree holds the name itself and every name with more labels before it, without regard to case. The empty subtree holds each
  name. `.example.com` is refused at reading: the RFC has a dot at the start only for URIs. So is a subtree with a `*`.
- **A wildcard** stands for each name that is one label, a dot, and what follows its `*.`. It is permitted only if one subtree
  holds all of them, and refused if an excluded subtree has any of them. So `*.example.com` isn't permitted by
  `a.example.com`, and is refused if that is excluded.
- An entry that is neither a host name nor `*.` and a host name, such as `_a.example`, is in no permitted subtree.
- **iPAddress.** An address and a mask of 4 or of 16 bytes each. The mask is ones and then zeros, or the certificate is refused at reading.
  IPv4 and IPv6 are one form: if only an IPv4 network is permitted, no IPv6 address is.
- **Each other form,** directoryName, rfc822Name and URI too, isn't processed. The chain is refused (`UnsupportedConstraints`) if the
  extension is critical, or if a certificate below has a name of the form. A subject that isn't empty counts as a
  directoryName, and as an rfc822Name too if there is no subjectAltName.
- **The work is bounded.** Every name in the certificates that were sent, times every subtree in them and in the anchor, is at most
  `policy.work` (`TooMuchWork`). Every entry of subjectAltName counts, and certificates that aren't looked at count too. For more than one anchor
  with the same name and key, the bound holds for each.

What is proved about this, apart from `IsTrusted`:

- [`names-exact`](lemmas/Allowed.antt#L360) in lemmas/Allowed.antt: the code accepts exactly what `Respects` says.
- [`touches-exact`](lemmas/Inside.antt#L284) and [`holds-exact`](lemmas/Inside.antt#L296) in lemmas/Inside.antt: the rules for a wildcard are the ones above, over all the names
  that it stands for.
- [`accepted-allowed`](lemmas/Served.antt#L81) in lemmas/Served.antt: if a chain is accepted for a host name, there is a path in it from
  the leaf to an anchor that may be used, and that name itself is in no excluded subtree of a certificate of that path or of that
  anchor, and in a permitted one of each that has any for dNSName.
- [`within-exact`](lemmas/Work.antt#L74) in lemmas/Work.antt: the bound is the product of the two numbers, although the code stops counting at 2^32.

## Decisions

Where the RFCs leave a choice, or this crate differs from them.

### Refused here

| What | Why |
| --- | --- |
| Names that differ in case or spaces. They are compared byte for byte | Section 7.1 asks for more. Section 4.1.2.6 has an authority encode its name in the same way in its own certificate and in what it issues, so the bytes are enough, and there are no tables |
| Versions 1 and 2, v3 without extensions, issuerUniqueID and subjectUniqueID | A certificate for a server needs a subjectAltName, and section 4.1.2.8 tells authorities to leave the identifiers out |
| nameConstraints that is critical and has a form of name that isn't processed, also if no certificate below has such a name | Section 4.2.1.10 asks for this only if there is one. The rule here is stricter and doesn't depend on what is found below |
| A leaf with nameConstraints | Section 4.2.1.10: only a certificate of an authority may have it |
| policyConstraints that isn't critical | Section 4.2.1.11: it has to be. A critical one is refused by the next row |
| Every critical extension apart from basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints | Section 4.2. In a certificate that isn't an anchor this includes a critical authorityKeyIdentifier, subjectKeyIdentifier, certificatePolicies, policyMappings, policyConstraints, inhibitAnyPolicy or TLS Feature, because nothing here acts on them |
| A leaf without extKeyUsage, with `LeafPurpose::Required` | Section 4.2.1.12 leaves it unrestricted. The CA/Browser Forum has authorities write one, and a client of the public web can ask for it |
| An anchor that isn't valid now, whose extKeyUsage has no serverAuth, or whose pathLenConstraint is too small | Section 6.1.1 (d) makes an anchor a name and a key, and section 6.2 lets a client limit it further. What the authority wrote about itself is the least that a client should hold it to. A caller that wants none of this has `bare_anchor` |
| nameConstraints that isn't a SEQUENCE of permittedSubtrees, excludedSubtrees or both; with an empty list; with a minimum or maximum; or with a base that isn't right for its form | Section 4.2.1.10 |
| In subjectAltName: an rfc822Name or a URI that isn't ASCII, a registeredID that is no OBJECT IDENTIFIER, a directoryName that is no Name, a dNSName with a control character | Section 4.2.1.6. A control character has no use in a name, and has been used to cut one short |
| In a Name: a UTF8String that isn't UTF-8, a PrintableString, NumericString or IA5String with other characters, a BMPString of odd length or with surrogates, a UniversalString whose length isn't a multiple of 4 or with a number that is no Unicode scalar value, any empty value, and the same attribute twice in one SET | Appendix A.1, X.680 section 41, and X.501 section 9.3 |
| extKeyUsage without serverAuth, in a leaf and in an authority. anyExtendedKeyUsage alone isn't enough | Section 4.2.1.12 allows a client to ask for the purpose that it needs. For an authority it is a rule of this crate, as in browsers and OpenSSL: the RFC doesn't say what the extension means there |
| A leaf with keyUsage and without digitalSignature | RFC 8446, section 4.4.2.2 |
| A leaf with cA, or with keyCertSign and without cA | The first is a rule of this crate: such a key should not run a server. For the second, section 4.2.1.9 says that keyCertSign MUST NOT be there |
| A leaf whose key no signature would be accepted under (`BadKey`) | It couldn't finish a handshake. The rules are below |
| pathLenConstraint above 127, or without cA; more than 64 extensions | No real chain needs the first. The second bounds the work of looking for duplicates |
| `BOOLEAN DEFAULT FALSE` with the FALSE written, an INTEGER that isn't in its shortest form, and all other BER | DER (X.690) |

### Accepted here

| What | Why |
| --- | --- |
| An anchor without basicConstraints or without keyUsage, that isn't signed by itself, or whose key identifiers differ | The caller says that it is an authority (section 6.1.1 (d)) |
| An intermediate certificate without keyUsage | Section 6.1.4 (n) asks for keyCertSign only if the extension is there. Section 4.2.1.3 tells authorities to write it |
| nameConstraints that isn't critical | Section 4.2.1.10 tells authorities to mark it. It counts in both cases |
| An anchor of version 1, without extensions, or with a critical key identifier, read by `parse_anchor` | Old roots have these. Nothing here uses a key identifier, so nothing is lost by accepting a critical one |
| An attribute value of any type that the row on names above doesn't list, with any bytes, if it isn't empty: a TeletexString, a VisibleString, a GeneralString, or a type that is no string | Nobody agrees on the alphabet of TeletexString (X.680 refers to T.61, and authorities wrote Latin 1), and section 4.1.2.4 allows none of the others in a DirectoryString. Names are only compared byte for byte |
| A dNSName that is no host name, such as `_a.example` or `*` | It is kept, and matches nothing |
| otherName, x400Address and ediPartyName with any contents | They aren't read |
| An authority without authorityKeyIdentifier or subjectKeyIdentifier, or with ones that don't match | Sections 4.2.1.1 and 4.2.1.2 ask authorities to write them, to help with finding a path. The signature decides |
| An authority whose basicConstraints isn't critical | Section 4.2.1.9 tells authorities to mark it. It is read and obeyed in both cases |
| A serial number of more than 20 bytes, 0, or a negative one | Section 4.1.2.2 asks clients to handle up to 20 bytes, and to be ready for 0 and negative ones. It doesn't ask them to take longer ones. The crate takes them because it uses the number for nothing, and gives its bytes to the caller. It has to be in its shortest form |
| certificatePolicies, policyMappings and the like that aren't critical | Section 4.2: a client may skip what it doesn't know. It does no processing of policies |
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
- **Name constraints** for other forms than dNSName and iPAddress. The crate refuses the chain where they could matter.
- **Revocation.** No CRL, no OCSP and no short list of blocked certificates. A revoked certificate is trusted until it ends.
- **Path building.** A chain in another order is refused, and so is one with an expired certificate for which there is another way.
  A missing certificate isn't fetched.
- **Certificate transparency.** Signed certificate timestamps aren't read.
- Certificate policies. Nothing says for which policy a chain is valid.
- **Rules of the CA/Browser Forum beyond RFC 5280,** apart from the serverAuth of the leaf and `max_lifetime`. No check that an
  intermediate certificate has a keyUsage: one without it is taken. No limit for how long an authority or an anchor is valid. The
  common name isn't compared with subjectAltName, and a leaf may have an anyExtendedKeyUsage beside serverAuth.
- **Whether an anchor is an authority, if it doesn't say.** One of version 1, or without basicConstraints or keyUsage, is taken.
- authorityKeyIdentifier and subjectKeyIdentifier are given to the caller, and not compared.

## What isn't proved

- **That the definitions are what the RFCs mean.** They were written by reading the text. The definitions to review are
  [specs/Written.antt](specs/Written.antt), [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt),
  [specs/WrittenNames.antt](specs/WrittenNames.antt), [specs/WrittenChain.antt](specs/WrittenChain.antt),
  [specs/WrittenAllowed.antt](specs/WrittenAllowed.antt), [specs/WrittenAlgorithms.antt](specs/WrittenAlgorithms.antt), for the limit of the
  work the sums in [specs/Work.antt](specs/Work.antt), and for keys and signatures
  [specs/Keys.antt](specs/Keys.antt) and [specs/Signatures.antt](specs/Signatures.antt).
- That a signature cannot be forged.
- How long it takes. Certificates are public, so nothing here hides them from someone who measures time.

## The proof

[specs/](specs) has each rule twice: as a function that says which error comes first (`Structure`, `Directory`, `Extensions`,
`Keys`, `Algorithms`, `Names`, `Allowed`, `Anchors`, `Chain`), and in the `Written` files as what a certificate, an identifier, a name or a chain is.
[proofs/](proofs) shows that the code computes the functions. [lemmas/](lemmas) shows that the functions and the written
definitions agree:

- `BodySound`, `BodyWritten`, `Directory`, `Strings`, `Constraints` and `ExtensionsExact` for certificates and roots. `Apart` shows
  that no two attributes of a SET are the same, although the code only compares neighbours: DER has them in order. `Found` and `Conditions` are for the rules
  about the list of extensions: that no two are the same is said with two places in the list, and that an extension says something
  with membership.
- `Identifiers` for the AlgorithmIdentifiers, those of RSASSA-PSS included.
- `Host` and `Matching` for names. `HostName` says that there are labels, and that the last one has something else than digits.
- `Suffixes` and `Wildcards` for the public suffixes.
- `Masks`, `Inside`, `Allowed`, `Work` and `Served` for name constraints.
- `ChainExact` and `Anchors` for chains: [`chain-exact`](lemmas/ChainExact.antt#L187) is the theorem about `IsTrusted`. `PathLength` proves that the count from the leaf upwards, which the code does, and
  max_path_length from the anchor downwards, which section 6.1.4 (l) and (m) describes and `IsTrusted` says, refuse the same
  chains. The pathLenConstraint of the anchor takes part: max_path_length starts at it if it is less than the length of the path.

## Tests

There are 613 tests. The certificates are made by [testdata/make.py](testdata/make.py) with throwaway keys. No private
key is stored, so a stored certificate can't be signed again. `--add` reads the cases again and makes certificates only for
a new group of cases.

- [vectors/x509/certificates.json](../../vectors/x509/certificates.json): 183 chains and 199 readings, from
  [cases.py](testdata/cases.py), [policies.py](testdata/policies.py), [fields.py](testdata/fields.py), [rules.py](testdata/rules.py) and
  [constraints.py](testdata/constraints.py). Its four ordinary
  chains are issued by the `openssl` command, and the other certificates are written byte by byte. Each error of
  `parse_certificate` and `validate_chain` is there, but for `UnsupportedParameters` and `UnknownAlgorithm`, which are in the
  second set. `vectors/verify.py` recomputes each answer with a reader of its own. `src/tests/made_*.rt` are the same cases.
- [testdata/strict.json](testdata/strict.json): 61 chains and 96 readings more, from [strict.py](testdata/strict.py),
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
| `constrained_leaf` | refused | trusted: it reads nameConstraints of a leaf, and they allow the name |
| `names_permitted_no_host` | refused | trusted: it takes `.example.com` for a name below `example.com` |
| `names_wildcard_excluded_in_part` | refused | trusted: it compares the text `*.example.com` with the excluded name |
| `names_mail_*`, `names_uri_*`, `names_directory_*`, `names_anchor_mail*` that are refused | refused | trusted: it processes these forms |
| `names_of_self_issued` | **trusted** | refused: it calls the self-issued certificate between a self-signed one |
| `names_anchor_second` | **trusted** | refused: it takes the first anchor with that name and key |
| `names_work_*` that are refused | refused | trusted: it wasn't told the limit |
| `no_purposes` | refused | trusted: it doesn't ask for extKeyUsage |
| `wildcard_below_a_suffix`, `wildcard_below_the_second_suffix`, `suffix_in_capitals`, `no_wildcards`, `wildcard_rule`, `exception_for_another`, `longest_rule`, `lifetime_too_long` | refused | trusted: it wasn't told the policy |
| `anchor_of_version_1` | **trusted** | refused: with `-x509_strict` it wants cA |
| `leaf_with_ca` | refused | trusted |
| `leaf_with_1024_bits`, `leaf_with_small_order` | refused | trusted: it doesn't judge these keys at its default security level |

In the second:

| Test | Here | OpenSSL |
| --- | --- | --- |
| `anchor_is_intermediate`, `constrained_above_the_anchor` | **trusted** | refused: it wants a self-signed anchor unless it is told `-partial_chain` |
| `wrong_order` | refused | trusted: it looks for a path |
| `root_counts_for_the_length`, `none_allowed`, `nine_certificates` | refused | trusted: it wasn't told the limit |
| `leaf_is_authority`, `leaf_is_authority_with_usage` | refused | trusted |
| `rsa_of_1024_bits`, `rsa_modulus_zero`, `leaf_of_small_order` | refused | trusted: it doesn't judge these keys at its default security level |
| `p384_with_sha512`, `rsa_with_sha1` | refused | trusted: it knows these algorithms |
| `ecdsa_with_null` | refused | trusted: it ignores the NULL |

`python3 crates/x509/testdata/make.py made --check`, and the same with `strict`, ask the `openssl` command again, and
compare the stored cases with the Python files.
