# x509

X.509 certificates for a TLS 1.3 client: it reads a certificate, checks its signature, and decides whether a chain is to be trusted for a server (RFC
5280, with the name rules of RFC 9525). Nothing here opens a connection, reads a file or knows the time. The caller gives the certificates, the
anchors, the time and the server.

## What it promises

Each function returns exactly what its specification says, for every input. All are total: they cannot panic and they terminate. The column "exactly
if" names a second definition, which is written like the text of the RFC, and which is proved to say the same.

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
| `unlimited_anchor(name, key)` | `specs.unlimited_anchor` | |
| `suffix_rules(rules)` | `specs.suffix_rules` | `Some(r)`: `AreRules` in [specs/WrittenNames.antt](specs/WrittenNames.antt), and `r` has these rules |
| `first_bad_rule(rules)` | `specs.first_bad` | `None`: `AreRules` |
| `public_policy(suffixes)` | the same name in [specs/Chain.antt](specs/Chain.antt) | `Some(p)`: there is a rule, and `p` is `for_public suffixes` |
| `server_to_server_policy()`, `private_policy(suffixes)` | `specs.private_policy`, the first with no rules | |
| `validate_chain(leaf, intermediates, anchors, now, server, policy)` | `specs.validate_chain` | `Ok(())`: `IsTrusted` in [specs/WrittenChain.antt](specs/WrittenChain.antt) |

There is no axiom, and no goal is open. What a signature is comes from the specifications of the `rsa`, `p256`, `p384` and `ed25519` crates, and what
DER is from the `der` crate. [PROOF.md](PROOF.md) says which file proves what.

**A `Certificate` is always one that was read.** Its fields are private, and so are those of `Body` and `Extensions`. They are read with functions of
the same names ([src/access.rt](src/access.rt)). Each `Certificate` carries a proof, which costs nothing at run time, that some input is its encoding:
`whole` is `(input : List ℕ) × IsWholeOf input body extensions`. The compiler asks for that proof wherever a `Certificate` is made or changed, also
inside this crate, and the functions `body` and `extensions` hand it on to other crates. It says that there is such an input, and not which one the
caller had. It says nothing about a `Body` alone, which can be copied out of a certificate. An `Anchor` has private fields too: it comes from a
certificate, with what that says about its use, or from `unlimited_anchor`.

## How it is used

```rust
// The Public Suffix List, one rule for each entry. The caller has to bring it. `None` means that it isn't right, and
// `first_bad_rule` says where. A call to another server has `server_to_server_policy()` instead, which needs no list.
let rules: [&[u8]; 3] = [b"co.uk", b"*.ck", b"!www.ck"];
let policy = public_policy(suffix_rules(&rules)?)?;
let anchor = parse_anchor(root_der)?;
let leaf = parse_certificate(leaf_der)?;
let middle = vec![parse_certificate(intermediate_der)?];
let server = ServerName::Host { name: b"server.example.com" };
validate_chain(&leaf, &middle, &[anchor], seconds_since_1970, server, policy)
```

**What the caller has to bring:** the time, the anchors, the name that it wanted to reach, and for the public web the list of suffixes. The `Policy`
says what else is asked. There are three with a name, and a caller can change each field.

| Field | `public_policy(rules)` | `server_to_server_policy()` | `private_policy(rules)` | What it does |
| --- | --- | --- | --- | --- |
| `purpose` | `Required` | `IfPresent` | `IfPresent` | `LeafPurpose::Required`: the leaf has an extKeyUsage with serverAuth. `IfPresent` also takes a leaf without extKeyUsage. One that has it needs serverAuth in it. Nothing changes for the certificates above it |
| `wildcards` | `true` | `true` | `true` | `false` means that no dNSName with a `*` counts. It is a wildcard only as the whole first label |
| `suffixes` | the caller's, at least one rule | none | the caller's, may be none | which names a wildcard is never for, see "Public suffixes". Without rules `*.co.uk` is for `a.co.uk` |
| `max_lifetime` | 398 days | `None` | `None` | how many seconds the leaf may be valid, with both ends |
| `most` | 8 | 8 | 8 | how many certificates there may be, with the leaf |
| `work` | 250,000 | 250,000 | 250,000 | the largest number of names times subtrees, see "The work is limited" |
| `signatures` | 32 | 32 | 32 | how many signatures may have to be checked, see there too |

Everything else is the same for the three: the rules for anchors, for names, for name constraints, for keys and for dates, and the limits.

- **`public_policy` is for a client that opens any address on the web,** as a browser does. It is strict, and it answers `None` for a list without
  rules, because then nothing would keep `*.co.uk` from being a certificate for every name below `co.uk`.
- **`server_to_server_policy` is for calls to servers that the operator chose.** The gateway uses it by default for its calls to vendors. The
  gateway's earlier verifier looks at no list of public suffixes and has no limit for the lifetime, and those calls must not stop because a list
  wasn't shipped or is old. What that leaves open is an authority that gives a certificate for `*.co.uk` to somebody. The rules of the CA/Browser
  Forum allow that only for whoever controls all of `co.uk`, and the client relies on that.
- **`private_policy` is for a private authority.** It differs from the one above only in the list, which the caller may bring.

**398 days** is the longest lifetime that the CA/Browser Forum allowed until 14 March 2026. Certificates that were issued before 15 March 2026 stay
valid into 2027, so the limit stays at 398 days here. For what was issued since then it is 200 days, and shorter ones are to come. `max_lifetime` can
follow when the last of the older certificates has ended: that is a future change.

### Public suffixes

`suffix_rules` takes the rules of the [Public Suffix List](https://publicsuffix.org/list/): a name (`co.uk`), `*.` and a name (`*.ck`), or `!` and a
name of at least two labels (`!www.ck`). A name is a host name in lower case, in its A-label form (`xn--`) and without a dot at the end. **A `*`
anywhere else than as the whole first label is refused,** such as `a.*.com`, `*.*.com` or `*a.com`. The format of the list allows no other place for
it either, and no rule of the list has one. For a list with anything else the answer is `None`, so that a rule can't silently do nothing, and
`first_bad_rule` gives the index of the first entry that is no rule. A `Policy` takes only checked rules.

[SUFFIXES.md](SUFFIXES.md) says how to make the entries from the file of the list, and which part of the file to take: for certificates the ICANN
part, because the whole list refuses some servers that work.

**What is the public suffix of a name.** The crate only has to know whether a name *is* a public suffix, so [src/suffixes.rt](src/suffixes.rt) answers
that:

1. The name is compared label by label with the rules, from the right, without regard to the case of ASCII letters. A name of the server is a host
   name already.
2. An exception rule `!E` matches if the name is `E` or ends with a dot and `E`. If one matches, the name is no public suffix. Its suffix would be `E`
   without its first label, which is shorter than the name.
3. Otherwise a rule matches the whole name if it is the same name, or if it is `*.T` and the name is one label, a dot and `T`. If there is such a
   rule, the name is a public suffix: no rule that matches can have more labels than the name.
4. Otherwise the name is a public suffix exactly if it has one label. Then no rule matched, and the rule `*` holds. A name with more labels has a
   shorter suffix, from a shorter rule or from `*`.

**When a wildcard is for a name.** `*.P` in a certificate is for the server `a.P` only if all of these hold:

1. The policy allows wildcards, and `P` has at least two labels.
2. `a.P` is no public suffix. With the rule `*.sch.uk`, and none for `sch.uk`, `*.sch.uk` isn't for `myschool.sch.uk`.
3. `P` is no public suffix. With the rule `co.uk`, `*.co.uk` isn't for `a.co.uk`.
4. There is no rule `*.P`, whatever its exceptions are. With `*.kobe.jp` and `!city.kobe.jp`, `*.kobe.jp` isn't for `city.kobe.jp` either, although
   that is no public suffix. A certificate can still have `city.kobe.jp` itself, or `*.city.kobe.jp`.

[specs/WrittenNames.antt](specs/WrittenNames.antt) has the algorithm of the list as its page states it, with the prevailing rule and the number of
labels of the suffix (`SuffixSize`), and the code is proved to agree with that for every list that `suffix_rules` takes. [SUFFIXES.md](SUFFIXES.md)
compares it with the text of the page line by line. The one difference is that a name with a dot at the end is refused.

[lemmas/Wildcards.antt](lemmas/Wildcards.antt) proves for every list that `suffix_rules` takes, and every name:

- [`wildcard-serves`](lemmas/Wildcards.antt#L65): if `*.P` is accepted for a name, neither the name nor `P` is a public suffix, and there is no rule
  `*.P`.
- [`suffix-by-itself`](lemmas/Wildcards.antt#L82): if the name or its parent is a public suffix, or the list has a rule `*.` for the parent, a
  certificate is for it only with that name itself as an entry.
- [`wildcard-below-suffix`](lemmas/Wildcards.antt#L54) and [`suffixes-only`](lemmas/Wildcards.antt#L113): a wildcard right below a public suffix is
  for no host name, in any case of letters.
- [`no-rules`](lemmas/Wildcards.antt#L146): without rules the answer is that of `matches_dns_name`, which has no policy and looks at no list.
- [`exception-rule`](lemmas/Wildcards.antt#L173): the name of an exception is no public suffix.
- [`star-rule`](lemmas/Wildcards.antt#L183): `*.x` makes each name that is one label and `x` a public suffix, unless there is an exception.

`validate_chain` goes through the list at most five times, whatever the certificate has in it. For the list of 23 December 2026, 10,636 rules, that is
0.1 ms on top of 0.5 ms for the shortest chain, so the list isn't sorted and there is no search to prove. `suffix_rules` takes 0.6 ms for it, once.

### Anchors

An **anchor** is a name and a key that the caller trusts, and what the certificate of the authority said about their use (`limits`): notBefore,
notAfter, whether it is for servers, pathLenConstraint, and the bytes of nameConstraints. `validate_chain` holds the anchor to these. The two dates
are seconds since the start of the year 0: `UNIX_EPOCH` less is the time that `now` counts in.

- `parse_anchor(der)` is for a store of roots. It takes what `parse_certificate` takes, and also version 1, version 3 without extensions, and an
  authorityKeyIdentifier or a subjectKeyIdentifier that is critical. The key still has to be of a known kind.
- `anchor_of(certificate)` takes a certificate that was read already.
- `unlimited_anchor(name, key)` has no limits: it is trusted at any time, and for everything (RFC 5280, section 6.1.1 (d)). It is right for a caller
  that has a name and a key from a configuration and no certificate, and that wants no end date, no path length and no name constraints for them. It
  isn't a way to use a certificate that the other two refuse.

**The first two take only the certificate of an authority.** A certificate that has any extension needs a basicConstraints with cA, and keyCertSign if
it has a keyUsage. Otherwise the answer is `AnchorNotAuthority`. So the certificate of a server can't become an anchor by accident because it says
nothing about being one. A certificate without extensions, which every one of version 1 is, has no place to say it, and `parse_anchor` takes it.
[`anchor_may-exact`](lemmas/Usage.antt#L32), [`anchor_of-exact`](lemmas/ExtensionsExact.antt#L337) and
[`root-exact`](lemmas/ExtensionsExact.antt#L341) prove the exact rule. None of the three functions checks a signature. To call one is to trust it.

**The chain has to arrive in order.** Each certificate is signed by the next, up to the first one that an anchor signed. TLS 1.3 only says that a
server SHOULD send them so (RFC 8446, section 4.4.2). There is no search for another path.

**Where the path ends.** As soon as an anchor has the issuer's name of a certificate, signed it, and may be used now, the path is complete. If there
are more anchors with the same name and key, one that may be used is enough. Nothing that comes after that certificate is looked at: not the root
itself, which section 4.4.2 lets a server send or leave out, and not a certificate for the same root from another authority. Only their number counts
for `most`. The certificate of the server is always checked, also if it is an anchor itself.

A certificate that the parser refuses has no place in `intermediates`. A caller that gets one from a server can cut the list there and validate what
comes before it: this can only make a chain fail, never pass wrongly.

## The order of the checks

`parse_certificate` gives the first error of this list.

1. `TooLarge`: more than 65,536 bytes. Nothing of it is read. Then `Malformed`: the outer SEQUENCE and its three parts, with an AlgorithmIdentifier
   that is a SEQUENCE of an OBJECT IDENTIFIER and at most one element.
2. `UnsupportedVersion`, and `Malformed` for the serial number and the inner AlgorithmIdentifier.
3. `AlgorithmMismatch`: the two AlgorithmIdentifiers aren't the same bytes.
4. `Malformed`: the names and the dates. `Malformed` or `UnsupportedKey`: the key. `Malformed`: the field of extensions.
5. `BadExtension`: the list, which has 1 to 64 extensions. `DuplicateExtension`. `UnknownCriticalExtension`. `NotCritical`: policyConstraints that
   isn't.
6. `BadExtension`: what is inside basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints, and more entries there than the table
   under "The work is limited" allows.
7. `EmptyName`: the issuer is empty, or the subject is although this is an authority or subjectAltName isn't critical.

`parse_anchor` has the same order, with the exceptions above. `BadExtension` is also for a critical key identifier that can't be read, and
`AnchorNotAuthority` is last.

`validate_chain` goes from the leaf upwards.

1. `TooLong`: there are more than `policy.most` certificates, with the leaf, and with those that aren't looked at. `TooMuchWork`: more signatures may
   have to be checked than `policy.signatures`, or they have too many names and subtrees.
2. The leaf: `NotYetValid`, `Expired`, `LifetimeTooLong`, `NameConstraints`, `LeafIsAuthority` (cA), `WrongUsage` (digitalSignature is missing, or
   keyCertSign is there), `WrongPurpose` (serverAuth, as `policy.purpose` asks), `WrongName` (with the rules of the policy for wildcards), `BadKey`.
3. If an anchor that may be used signed the certificate, the answer is `Ok`.
4. The next certificate: `IssuerMismatch`, `NotYetValid`, `Expired`, `NotAuthority` (cA), `WrongUsage` (keyCertSign), `WrongPurpose`, `PathTooLong`.
   Then its nameConstraints for all the certificates below: `UnsupportedConstraints`, `ForbiddenName`. Then the signature that its key should have
   made on the certificate below: `UnknownAlgorithm`, `UnsupportedParameters`, `BadSignature`. Then step 3 for this one.
5. After the last one, why the first anchor that signed it may not be used: `AnchorNotYetValid`, `AnchorExpired`, `AnchorPurpose` (extKeyUsage without
   serverAuth), `AnchorPathTooLong` (its pathLenConstraint), and for its nameConstraints `TooMuchWork`, `UnsupportedConstraints`, `ForbiddenName`. If
   no anchor signed it: `UnknownAlgorithm`, `UnsupportedParameters`, or `UntrustedRoot`.

An error says why this chain was refused first. It doesn't say that everything else was in order.

## Names

- Only subjectAltName counts. The common name is never looked at (RFC 9525, section 2).
- A host name has at most 253 bytes. It is ASCII labels with single dots between them. Each label has 1 to 63 letters, digits and hyphens, and no
  hyphen at either end (RFC 1034, section 3.5, and RFC 1123, section 2.1). The name that is asked for has to be one, or a wildcard would stand for a
  label that no host has (RFC 9525, section 6.3). An internationalized name has to be in its A-label form (`xn--`).
- **A dot at the end is refused,** in the name that is asked for and in the entry of the certificate. A caller that has `example.com.` takes the dot
  away first.
- A name whose last label has only digits is no host name. So `192.0.2.7` never meets a dNSName. For an address use `ServerName::Address` with its 4
  or 16 bytes, which has to be equal to an iPAddress. No certificate is for an IPv4 address that is written as one of IPv6 (`::ffff:192.0.2.7`): ask
  for its 4 bytes.
- The case of ASCII letters doesn't count.
- `*` is a wildcard only as the whole first label. It stands for exactly one label and needs two more after it: `*.example.com` is for
  `a.example.com`, and not for `example.com` or `a.b.example.com`. `*.com`, `a*.example.com` and `*.*.example.com` are for no host. `*.co.uk` is for
  `a.co.uk`, unless the rules of the policy say otherwise or it allows no wildcards.

## Name constraints

nameConstraints (RFC 5280, section 4.2.1.10) of an intermediate certificate or of a trust anchor say which names the certificates below may have. Here
they count for every dNSName, iPAddress and directoryName of each certificate below, the leaf and the ones between. The subject is a directoryName
too, unless it is empty. A self-issued certificate is passed over, unless it is the leaf (section 6.1.3 (b) and (c)). The constraints of each
certificate are asked about on their own, so permitted subtrees are intersected and excluded ones add up (section 6.1.4 (g)). The definition is
`Respects` in [specs/WrittenAllowed.antt](specs/WrittenAllowed.antt).

**An extension that isn't critical counts in the same way as a critical one.** Section 4.2.1.10 has authorities mark it critical. If one forgot to, a
client that skips it would let the authority below sign for names that it was not given. So nothing depends on the mark, and `constraints_critical()`
of an anchor is only for information.

- **What is excluded counts first.** A name is refused if an excluded subtree has it, whatever is permitted. If there are permitted subtrees of a
  form, one of them has to hold each name of that form.
- **dNSName.** A subtree holds the name itself and every name with more labels before it, without regard to case. The empty subtree holds each name.
  **With a dot at the start,** `.example.com` holds each name with at least one label more, and not `example.com` itself. The RFC has this form only
  for URIs, but authorities write it for dNSName too, and other implementations read it so. A subtree with a `*` is refused at reading.
- **A wildcard** stands for each name that is one label, a dot, and what follows its `*.`. It is permitted only if one subtree holds all of them, and
  refused if an excluded subtree has any of them. So `*.example.com` isn't permitted by `a.example.com`, and is refused if that is excluded.
- An entry that is neither a host name nor `*.` and a host name, such as `_a.example`, is in no permitted subtree.
- **iPAddress.** An address and a mask of 4 or of 16 bytes each. The mask is ones and then zeros, or the certificate is refused at reading. IPv4 and
  IPv6 are one form: if only an IPv4 network is permitted, no IPv6 address is.
- **An IPv4 address that is written as one of IPv6** (`::ffff:0:0/96`) is refused wherever it would have to be compared, so it can't get around a rule
  for the address that it stands for. As an entry of a certificate below it is in no permitted network and in every excluded one. As a subtree it is
  refused at reading. As the server that is asked for, no certificate is for it: the caller has to ask for the 4 bytes.
- **directoryName.** A subtree holds each Name that begins with all of its RelativeDistinguishedNames, **each one byte for byte as in the subtree.**
  Section 7.1 has more: strings of other types, capital letters and spaces may differ and still be equal. This crate is stricter, in the safe
  direction on both sides. A name that isn't written with the same bytes isn't permitted. If a subtree for directoryName is excluded, bytes can't show
  that a name is *not* below it, so every certificate below that has a subject or a directoryName is refused (`ForbiddenName`). That is nearly every
  certificate, so an authority with such an excluded subtree is of no use here.
- **Each other form,** rfc822Name, URI, otherName and the rest, isn't processed. The chain is refused (`UnsupportedConstraints`) only if a certificate
  below has a name of that form in subjectAltName. If it has no subjectAltName, an emailAddress in its subject counts as an rfc822Name (section
  4.2.1.10). For this the bytes of the attribute type are searched for in the subject, so a subject that has them by chance is refused too.

What is proved about this, apart from `IsTrusted`:

- [`names-exact`](lemmas/Allowed.antt#L347) in lemmas/Allowed.antt: the code accepts exactly what `Respects` says.
- [`touches-exact`](lemmas/Inside.antt#L283) and [`holds-exact`](lemmas/Inside.antt#L301) in lemmas/Inside.antt: the rules for a wildcard are the ones
  above, over all the names that it stands for. [`below-exact`](lemmas/Below.antt#L55) in lemmas/Below.antt is the rule for the dot at the start.
- [`under-exact`](lemmas/Prefixes.antt#L38) and [`under-parts`](lemmas/Prefixes.antt#L104) in lemmas/Prefixes.antt: a subtree for directoryName holds
  the names whose list of parts begins with its own.
- [`mapped-exact`](lemmas/Mapped.antt#L15) in lemmas/Mapped.antt: which addresses of IPv6 stand for one of IPv4.
- [`accepted-allowed`](lemmas/Served.antt#L120) in lemmas/Served.antt: if a chain is accepted for a host name, there is a path in it from the leaf to
  an anchor that may be used, and that name itself is in no excluded subtree of a certificate of that path or of that anchor, and in a permitted one
  of each that has any for dNSName.
- [`accepted-allowed-address`](lemmas/Served.antt#L148) in lemmas/Served.antt: the same for an IP address and the networks, and the address isn't one
  of IPv4 written as one of IPv6.

## The work is limited

What a server sends may be made to cost as much as it can. These numbers bound it, for every input. The first ones are fixed. `BadExtension` is the
answer above them, or the error that is named. The last column is the most that was seen on 23 December 2026 in 280 certificates that 93 public
servers sent, and in the root stores of macOS and Mozilla.

| What | At most | Seen |
| --- | --- | --- |
| bytes of one certificate | 65,536 (`TooLarge`) | 4,191 |
| bytes of a dNSName in subjectAltName | 253, the longest name in the DNS (RFC 1035, section 2.3.4). A dNSName in nameConstraints is a host name, so it has the same limit | 50 |
| entries of subjectAltName | 2,048 | 95 |
| purposes in extKeyUsage | 64 | 2 |
| subtrees, permitted and excluded, each | 1,024 | 8 |
| RelativeDistinguishedNames in one Name | 32 (`Malformed`) | 12 |
| extensions, of which every two are compared | 64 | 12 |
| exponent of an RSA key | 65,537 | 65,537 |

The certificates of the vector suites that a client should accept are below all of these numbers too. The other forms of names have no limit of their
own, but for the size of the certificate. The next ones are in `Policy`, and the caller can change them. `validate_chain` checks them before anything
else, and the answer above them is `TooLong` or `TooMuchWork`.

| What | At most | Counted how |
| --- | --- | --- |
| certificates that were sent | `most`, 8 | with the leaf, and those that aren't looked at |
| signatures | `signatures`, 32 | each certificate once for every anchor that has the name of its issuer, and each intermediate certificate once more for the one that it should have signed. This is enough for 7 intermediate certificates and 25 anchors with the same name |
| names times subtrees | `work`, 250,000 | all names of the certificates that were sent, times all subtrees in them. For each anchor that would end the path, those of the anchor are added. **Each entry of subjectAltName is a name, and the subject is always one more,** so the product is 0 only if there are no subtrees |

What is proved in [lemmas/Checks.antt](lemmas/Checks.antt) for one call of `validate_chain`. `s` is `policy.signatures` and `w` is `policy.work`:

| Theorem | It says |
| --- | --- |
| [`checks-few`](lemmas/Checks.antt#L113) | at most `s` signatures are checked |
| [`pairs-few`](lemmas/Checks.antt#L275) | for the constraints of the certificates that were sent, at most `w` pairs of a name and a subtree are compared |
| [`anchor_pairs-few`](lemmas/Checks.antt#L289) | for the constraints of all anchors together at most `s` times `w` pairs. The anchors come from the caller and not from the server |
| [`bytes-few`](lemmas/Checks.antt#L338) | the bytes compared for the certificates that were sent are at most their subtrees times the bytes of all their names |
| [`bytes-sized`](lemmas/Checks.antt#L330) | for one list of constraints and one certificate, at most the number of subtrees times the bytes of its names |
| [`few-exact`](lemmas/Work.antt#L84), [`within-exact`](lemmas/Work.antt#L91) in lemmas/Work.antt | the limits are for the numbers themselves, although the code stops counting at 2^32 |

With the usual policy the pairs bound the bytes too, by arithmetic that isn't a theorem here: 250,000 pairs with a dNSName are at most 63 MB, and with
a directoryName at most 131 MB, because the names and the subtrees share the 512 KiB of eight certificates.

These theorems are about [specs/Checks.antt](specs/Checks.antt), which follows the functions of `validate_chain` step by step and counts. That the
code takes these steps and no others is by reading: a contract speaks about the answer, and not about the way to it. For one pair the code goes
through the bytes of the name a small fixed number of times: to look for its dots, to check that it is a host name, and to compare it once as an
excluded and once as a permitted name.

Measured on 23 December 2026 in a Linux container on a laptop, built with `-c opt`, while other work kept the load near 40 on 12 processors. The first
number is the fastest run, the second the middle one. The slowest call that was found, 249,996 pairs of host names of 250 bytes and 32 signatures of
P-384, takes 0.51 s (0.72 s). With one signature for each certificate it is 0.32 s (0.47 s), and 32 signatures alone take 0.25 s (0.45 s) for P-384
and 0.07 s to 0.15 s (0.27 s) for RSA-4096. To read one certificate takes at most 0.7 ms. Not measured: several anchors with the same name, the same
key and many constraints each, for which `anchor_pairs-few` allows more. Only the caller can make such a list.

## Decisions

Where the RFCs leave a choice, or this crate differs from them.

### Refused here

| What | Why |
| --- | --- |
| Names that differ in case or spaces. They are compared byte for byte | Section 7.1 asks for more. Section 4.1.2.6 has an authority encode its name in the same way in its own certificate and in what it issues, so the bytes are enough, and there are no tables |
| Versions 1 and 2, v3 without extensions, issuerUniqueID and subjectUniqueID | A certificate for a server needs a subjectAltName, and section 4.1.2.8 tells authorities to leave the identifiers out |
| A certificate below nameConstraints that has a name of a form that isn't processed, whether the extension is critical or not | Section 4.2.1.10 has a client process the constraint or refuse the certificate if it is critical. The rule here is the same if it isn't, see "Name constraints" |
| A directoryName that isn't written byte for byte as in the permitted subtree, and every directoryName below an excluded one | Section 7.1 compares without regard to case, spaces and the type of the string. Here such a name is refused and never accepted wrongly |
| An address of IPv6 that stands for one of IPv4 (`::ffff:0:0/96`), in a subtree, below a subtree for networks, and as the server | RFC 5280 doesn't mention them. Compared as 16 bytes they would get around a rule for the 4 |
| An anchor with extensions, and without basicConstraints with cA, or with a keyUsage without keyCertSign | Section 4.2.1.9: without cA the key must not be used to check the signatures of certificates. Section 6.1.1 (d) leaves the choice of anchors to the caller, but a certificate of a server among the roots is more likely a mistake |
| A leaf with nameConstraints | Section 4.2.1.10: only a certificate of an authority may have it |
| policyConstraints that isn't critical | Section 4.2.1.11: it has to be. A critical one is refused by the next row |
| Every critical extension apart from basicConstraints, keyUsage, extKeyUsage, subjectAltName and nameConstraints | Section 4.2. In a certificate that isn't an anchor this includes a critical authorityKeyIdentifier, subjectKeyIdentifier, certificatePolicies, policyMappings, policyConstraints, inhibitAnyPolicy or TLS Feature, because nothing here acts on them |
| A leaf without extKeyUsage, with `LeafPurpose::Required` | Section 4.2.1.12 leaves it unrestricted. The CA/Browser Forum has authorities write one, and a client of the public web can ask for it |
| An anchor that isn't valid now, whose extKeyUsage has no serverAuth, or whose pathLenConstraint is too small | Section 6.1.1 (d) makes an anchor a name and a key, and section 6.2 lets a client limit it further. What the authority wrote about itself is the least that a client should hold it to. A caller with a name and a key, and no certificate, has `unlimited_anchor` |
| nameConstraints that isn't a SEQUENCE of permittedSubtrees, excludedSubtrees or both; with an empty list; with a minimum or maximum; or with a base that isn't right for its form | Section 4.2.1.10 |
| In subjectAltName: an rfc822Name or a URI that isn't ASCII, a registeredID that is no OBJECT IDENTIFIER, a directoryName that is no Name, a dNSName with a control character | Section 4.2.1.6. A control character has no use in a name, and has been used to cut one short |
| In a Name: a UTF8String that isn't UTF-8, a PrintableString, NumericString or IA5String with other characters, a BMPString of odd length or with surrogates, a UniversalString whose length isn't a multiple of 4 or with a number that is no Unicode scalar value, any empty value, and the same attribute twice in one SET | Appendix A.1, X.680 section 41, and X.501 section 9.3 |
| extKeyUsage without serverAuth, in a leaf and in an authority. anyExtendedKeyUsage alone isn't enough | Section 4.2.1.12 allows a client to ask for the purpose that it needs. For an authority it is a rule of this crate, as in browsers and OpenSSL: the RFC doesn't say what the extension means there |
| A leaf with keyUsage and without digitalSignature | RFC 8446, section 4.4.2.2 |
| A leaf with cA, or with keyCertSign and without cA | The first is a rule of this crate: such a key should not run a server. For the second, section 4.2.1.9 says that keyCertSign MUST NOT be there |
| A leaf whose key no signature would be accepted under (`BadKey`) | It couldn't finish a handshake. The rules are below |
| pathLenConstraint above 127, or without cA; anything above a number in "The work is limited" | No real chain needs the first. The second keeps a server from choosing how much work the client has |
| `BOOLEAN DEFAULT FALSE` with the FALSE written, an INTEGER that isn't in its shortest form, and all other BER | DER (X.690) |

### Accepted here

| What | Why |
| --- | --- |
| An anchor without keyUsage, that isn't signed by itself, or whose key identifiers differ | The caller says that it is an authority (section 6.1.1 (d)) |
| An intermediate certificate without keyUsage | Section 6.1.4 (n) asks for keyCertSign only if the extension is there. Section 4.2.1.3 tells authorities to write it |
| nameConstraints that isn't critical | Section 4.2.1.10 tells authorities to mark it. It counts in the same way in both cases |
| nameConstraints for a dNSName with a dot at the start | It means each name below, as other implementations read it. The RFC has the dot only for URIs |
| An anchor of version 1, one of version 3 without extensions, or one with a critical key identifier, read by `parse_anchor` | Old roots have these. The first two have no place to say that they are authorities. Nothing here uses a key identifier, so nothing is lost by accepting a critical one |
| An attribute value of any type that the row on names above doesn't list, with any bytes, if it isn't empty: a TeletexString, a VisibleString, a GeneralString, or a type that is no string | Nobody agrees on the alphabet of TeletexString (X.680 refers to T.61, and authorities wrote Latin 1), and section 4.1.2.4 allows none of the others in a DirectoryString. Names are only compared byte for byte |
| A dNSName that is no host name, such as `_a.example` or `*` | It is kept, and matches nothing |
| otherName, x400Address and ediPartyName with any contents | They aren't read |
| An authority without authorityKeyIdentifier or subjectKeyIdentifier, or with ones that don't match | Sections 4.2.1.1 and 4.2.1.2 ask authorities to write them, to help with finding a path. The signature decides |
| An authority whose basicConstraints isn't critical | Section 4.2.1.9 tells authorities to mark it. It is read and obeyed in both cases |
| A serial number of more than 20 bytes, 0, or a negative one | Section 4.1.2.2 asks clients to handle up to 20 bytes, and to be ready for 0 and negative ones. It doesn't ask them to take longer ones. The crate takes them because it uses the number for nothing, and gives its bytes to the caller. It has to be in its shortest form |
| certificatePolicies, policyMappings and the like that aren't critical | Section 4.2: a client may skip what it doesn't know. It does no processing of policies |
| A leaf without extKeyUsage, with `LeafPurpose::IfPresent` | Section 4.2.1.12: then it isn't restricted |
| A common name that isn't in subjectAltName | RFC 9525, section 2: the common name isn't used |
| A wildcard for a public suffix, such as `*.co.uk`, if the policy has no rule for it | There is no list of them here |
| An authorityInfoAccess that isn't critical and is malformed | It isn't read |
| GeneralizedTime for a year before 2050 | Section 4.1.2.5: a client has to read both forms |
| RSASSA-PSS parameters with trailerField 1 written out | RFC 4055, section 3.1, asks for it, although DER leaves a default out |

## Keys and algorithms

| Key | In the certificate | As the key of the leaf |
| --- | --- | --- |
| RSA | `rsaEncryption` with NULL | 2048 to 4096 bits, a multiple of 8; both numbers odd; the exponent from 3 to 65537. The `rsa` crate has this rule with a larger limit for the exponent and doesn't export it. It is written again in [src/key_policy.rt](src/key_policy.rt) and proved to be that crate's `key_accepted` and the smaller limit |
| P-256, P-384 | `id-ecPublicKey` with the named curve, uncompressed | a point of the curve |
| Ed25519 | without parameters | a point, and not one of small order |

**The exponent of an RSA key is at most 65537,** for every signature that is checked here and for the key of the server. The work of a check grows
with the length of the exponent, and the server chooses it. The rules of the CA/Browser Forum have authorities use an odd number of 3 or more, and
recommend 2^16 + 1 to 2^256 - 1. Of the RSA roots of macOS and Mozilla all have 65537, but for two with 3 and one with 43147. In 280 certificates from
93 public servers all have 65537. So a chain with a larger exponent, which the rules allow, is refused here: `BadKey` for the server and
`BadSignature` for an authority.

A key with the identifier id-RSASSA-PSS is refused (`UnsupportedKey`). A client that uses this crate must not offer the `rsa_pss_pss_*` algorithms of
TLS 1.3. The parser itself doesn't check sizes or curves. For an authority the signature check does: nothing is accepted under a key that breaks these
rules.

| Signature | Parameters |
| --- | --- |
| RSASSA-PKCS1-v1_5 with SHA-256, SHA-384 or SHA-512 | NULL, or none (RFC 4055, section 5) |
| RSASSA-PSS with the same hashes | read field by field (RFC 4055, section 3.1): the hash and the hash of MGF1 are the same, each with NULL or without; the salt is as long as the hash; trailerField is absent or 1 |
| ECDSA with SHA-256 or SHA-384, each on P-256 or P-384 | none (RFC 5758, section 3.2) |
| Ed25519, checked strictly | none (RFC 8410, section 3) |

Any mixture of the two hashes and the two curves is accepted, because RFC 5758 names no curve for a hash. Of SHA-384 on P-256 the first 32 bytes
count, and SHA-256 on P-384 counts whole (FIPS 186-5, section 6.4.2, step 3). **SHA-256 on P-384 is a choice of this crate:** section 6.1.1 of FIPS
186-5 says that a hash weaker than the curve shall not be used. Such a signature is as strong as one on P-256 with SHA-256, which is accepted too.

A known algorithm with other parameters is `UnsupportedParameters`. ECDSA with SHA-512 and everything with SHA-1 or MD5 is unknown here.

## Not here

- **A list of public suffixes.** The caller supplies it in `Policy`, and has to keep it up to date.
- **Name constraints** for other forms than dNSName, iPAddress and directoryName. The crate refuses the chain where they could matter.
- **Revocation.** No CRL, no OCSP and no short list of blocked certificates. A revoked certificate is trusted until it ends.
- **Path building.** A chain in another order is refused, and so is one with an expired certificate for which there is another way. A missing
  certificate isn't fetched.
- **Certificate transparency.** Signed certificate timestamps aren't read.
- Certificate policies. Nothing says for which policy a chain is valid.
- **Rules of the CA/Browser Forum beyond RFC 5280,** apart from the serverAuth of the leaf and `max_lifetime`. No check that an intermediate
  certificate has a keyUsage: one without it is taken. No limit for how long an authority or an anchor is valid. The common name isn't compared with
  subjectAltName, and a leaf may have an anyExtendedKeyUsage beside serverAuth.
- **Whether an anchor without extensions is an authority.** One of version 1 has no place to say it, and is taken.
- **Trust in the certificate of one server alone.** `anchor_of` refuses it, and there is no function that compares a leaf with a stored one.
- authorityKeyIdentifier and subjectKeyIdentifier are given to the caller, and not compared.

## What isn't proved

- **That the definitions are what the RFCs mean.** They were written by reading the text. The definitions to review are
  [specs/Written.antt](specs/Written.antt), [specs/WrittenExtensions.antt](specs/WrittenExtensions.antt),
  [specs/WrittenNames.antt](specs/WrittenNames.antt), [specs/WrittenChain.antt](specs/WrittenChain.antt),
  [specs/WrittenAllowed.antt](specs/WrittenAllowed.antt), [specs/WrittenAlgorithms.antt](specs/WrittenAlgorithms.antt), for the limits of the work the
  sums in [specs/Work.antt](specs/Work.antt) and the steps in [specs/Checks.antt](specs/Checks.antt), and for keys and signatures
  [specs/Keys.antt](specs/Keys.antt) and [specs/Signatures.antt](specs/Signatures.antt).
- That a signature cannot be forged.
- **That the code takes the steps that `specs/Checks.antt` counts.** The numbers are proved for the count.
- How long it takes. Certificates are public, so nothing here hides them from someone who measures time.

## Tests

There are 711 tests. The certificates are made by [testdata/make.py](testdata/make.py) with throwaway keys. No private key is stored, so a stored
certificate can't be signed again. `--add` reads the cases again and makes certificates only for a new group of cases.

- [vectors/x509/certificates.json](../../vectors/x509/certificates.json): 254 chains and 211 readings, from [cases.py](testdata/cases.py),
  [policies.py](testdata/policies.py), [fields.py](testdata/fields.py), [rules.py](testdata/rules.py), [constraints.py](testdata/constraints.py),
  [forms.py](testdata/forms.py) and [bounds.py](testdata/bounds.py). Its four ordinary chains are issued by the `openssl` command, and the other
  certificates are written byte by byte. Each error of `parse_certificate` and `validate_chain` is there, but for `TooLarge`, which has a test by
  hand, and for `UnsupportedParameters` and `UnknownAlgorithm`, which are in the second set. `vectors/verify.py` recomputes each answer with a reader
  of its own. `src/tests/made_*.rt` are the same cases.
- [testdata/strict.json](testdata/strict.json): 61 chains and 96 readings more, from [strict.py](testdata/strict.py), for the ends of a path, anchors,
  times, names, keys, critical extensions and forms that aren't DER. `src/tests/strict_*.rt` are the same cases.
- The certificates of RFC 8448, a chain of P-384 keys from a public server at a fixed time, and tests by hand for identifiers, host names, wildcards,
  policies, anchors, strings, keys and forms of signatures. [src/tests/caps.rt](src/tests/caps.rt) has each limit for one certificate at its last good
  number and one above.
- [src/tests/suffix_cases.rt](src/tests/suffix_cases.rt): the check cases that the Public Suffix List publishes with it (`tests/tests.txt`, public
  domain), 73 of 78, with the 20 rules of the list that they need. The list itself isn't in this repository. The other five aren't names of a host:
  one is no text at all, and four start with a dot.

Each chain was shown to `openssl verify` too. [testdata/README.md](testdata/README.md) lists the ones where its verdict is another, and why.

`python3 crates/x509/testdata/make.py made --check`, and the same with `strict`, ask the `openssl` command again, and compare the stored cases with
the Python files.
