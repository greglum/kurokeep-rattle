# The Public Suffix List

`suffix_rules` takes the rules of the [Public Suffix List](https://publicsuffix.org/list/) from the caller. The list isn't in this repository.

## Loading it

The file is UTF-8 with one rule on a line. The program leaves out each line that is
empty or only white space, and each one that starts with `//`. Of each other line it takes what comes before the first white space.
It puts that in lower case and in Unicode form NFC, and turns each label that isn't ASCII into `xn--` and its Punycode (RFC 3492). `!`
and `*.` stay. What it has then are the entries for `suffix_rules`, in any order. The list of 23 December 2026 has 10,636
rules, 326 of them with a `*` and 8 with a `!`. 459 aren't ASCII and would be refused as they are written. After these steps `suffix_rules` takes all of them.

## Which part of the file

The comments of the file mark two parts. The names under ICANN are given out by registries (6,953 rules). Those under PRIVATE
belong to companies that let their customers use names below them. For certificates the ICANN part alone is the better choice, and the rules of the
CA/Browser Forum about wildcards let an authority go by that part too. With PRIVATE as well, the check is stricter, and it refuses servers that work:
a company whose own domain is listed there can't serve its own hosts with a wildcard for it. Of 93 public servers that were asked on
23 December 2026, `public_policy` took the chains of all with the ICANN part, and refused 1 with the whole list, the API of a large cloud provider. Without PRIVATE,
a certificate for `*.P` is for the hosts of all customers below `P`, and only the company can get one, because it controls `P`. The crate takes either list.

## The algorithm, compared

The page of the list describes it ([Format](https://github.com/publicsuffix/list/wiki/Format), "Formal algorithm", read on 23 December 2026). The steps of this crate are in the [README](README.md), under "Public suffixes".

| The page | Here |
| --- | --- |
| "The domain, as well as all rules [...] must be canonicalized in the normal way for hostnames - lower-case, Punycode" | The caller does it for the rules, or they are refused. Of the name, capital letters are the same as small ones, and a label that isn't ASCII makes it no host name, which is refused |
| Each line up to the first white space, comments, empty lines | the program that loads the list |
| "Empty labels are not permitted" | the same: neither a rule nor a name can have one |
| A domain matches if it has as many labels as the rule or more, and each pair from the right is identical or the label of the rule is `*` | the same (`MatchesRule`, `MatchesException`). An exception rule matches each name that ends with it |
| "If no rules match, the prevailing rule is `*`" | the same: the last label is the suffix |
| "If more than one rule matches, the prevailing rule is the one which is an exception rule" | the same. If several exceptions match, the page doesn't say which one prevails. Here a name for which any of them matches is no public suffix |
| "If there is no matching exception rule, the prevailing rule is the one with the most labels" | the same |
| "If the prevailing rule is a exception rule, modify it by removing the leftmost label" | the same. An exception of one label would leave nothing, so it is refused as a rule |
| "A trailing dot shall be added if the domain included one" | **different:** a name with a dot at the end is refused before any rule is looked at |
| "The registered or registrable domain is the public suffix plus one additional label" | not computed |
