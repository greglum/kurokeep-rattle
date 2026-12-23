# Where OpenSSL has another verdict

[make.py](make.py) makes the certificates of the tests with throwaway keys and shows each chain to OpenSSL.

Each chain was shown to `openssl verify -x509_strict -purpose sslserver` (OpenSSL 4.1.0). It gives the same verdict,
apart from these. In the first set:

| Test | Here | OpenSSL |
| --- | --- | --- |
| `chain_too_long` | refused | trusted: it wasn't told the limit |
| `part_of_a_label` | refused | trusted: it lets `a*.example.com` stand for `abc.example.com` |
| `encipherment_only` | refused | trusted: keyEncipherment was enough before TLS 1.3 |
| `constrained_leaf` | refused | trusted: it reads nameConstraints of a leaf, and they allow the name |
| `names_permitted_no_host` | refused | trusted: it takes `.example.com` in subjectAltName for a name below `example.com` |
| `names_wildcard_excluded_in_part` | refused | trusted: it compares the text `*.example.com` with the excluded name |
| `names_mail_*_there`, `names_uri_not_critical_there`, `names_anchor_mail_there`, `forms_mail_of_authority` | refused | trusted: it processes these forms |
| `forms_directory_other_type`, `forms_directory_other_case` | refused | trusted: it compares names without regard to case and type |
| `forms_directory_excluded_other`, `forms_directory_in_names_excluded` | refused | trusted: it can tell that the name isn't the excluded one |
| `forms_mapped*` that are refused | refused | trusted: it takes an IPv4 address as 16 bytes for one of IPv6 |
| `names_of_self_issued` | **trusted** | refused: it calls the self-issued certificate between a self-signed one |
| `names_anchor_second` | **trusted** | refused: it takes the first anchor with that name and key |
| `names_work_*` and `bounds_signatures_*` that are refused | refused | trusted: it wasn't told the limit |
| `no_purposes` | refused | trusted: it doesn't ask for extKeyUsage |
| `wildcard_below_a_suffix`, `wildcard_below_the_second_suffix`, `suffix_in_capitals`, `no_wildcards`, `wildcard_rule`, `wildcard_rule_for_the_name`, `wildcard_rule_and_exception`, `exception_for_another`, `longest_rule`, `bounds_wildcard_for_*`, `lifetime_too_long` | refused | trusted: it wasn't told the policy |
| `bounds_exponent_65539`, `bounds_exponent_65539_of_authority` | refused | trusted: it takes larger exponents |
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
