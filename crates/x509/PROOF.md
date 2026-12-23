# The proof of x509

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
- `Suffixes`, `Stars` and `Wildcards` for the public suffixes, and `Policies` for the policy that needs some.
- `Masks`, `Mapped`, `Below`, `Prefixes`, `Inside`, `Allowed` and `Served` for name constraints.
- `Work` for the limits, and `Checks` for what they bound.
- `ChainExact` and `Anchors` for chains: [`chain-exact`](lemmas/ChainExact.antt#L187) is the theorem about `IsTrusted`. `PathLength` proves that the count from the leaf upwards, which the code does, and
  max_path_length from the anchor downwards, which section 6.1.4 (l) and (m) describes and `IsTrusted` says, refuse the same
  chains. The pathLenConstraint of the anchor takes part: max_path_length starts at it if it is less than the length of the path.
