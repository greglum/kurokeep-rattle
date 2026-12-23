# bytetext

Small functions over byte strings that several crates need: cutting, splitting, trimming, comparing and joining. HTTP
fields, paths and settings are bytes here, and `utf8` says when they are text.

## What it promises

Every function is `#[total]`: it ends and can't panic. Each is equal to its definition in
[specs/Bytes.antt](specs/Bytes.antt), which other crates use in their own definitions.

- `cut(text, mark)`: what stands before the first `mark`, and what follows it if there is one. `split` cuts at every
  mark, and gives an empty piece where two marks meet.
- `trim` takes spaces and tabs from both ends. `lower` changes only `A` to `Z`.
- `same`, `same_name` (without regard to the case of `A` to `Z`), `starts_with`, `has_byte`, `all_visible` (0x21 to
  0x7e), `is_digits` (at least one digit and nothing else).
- `decimal(number)`: only digits, and reading them gives the number back.
- `front`, `past`, `copied`, `append`.

`same` compares through [ct](../ct), so it is the comparison to use for a token. Only the two lengths change its work.

[lemmas/Pieces.antt](lemmas/Pieces.antt) has what crates above need of the definitions, such as `same_iff`:
`same xs ys ≡ true` exactly if `xs ≡ ys`.

## Checked

`bazel build //crates/bytetext:all` with no axioms. `bazel test //crates/bytetext:bytetext_test` runs handwritten cases.

## Not proved

- How long anything takes. All but `same` branch on the bytes.
- That `decimal` writes no zero in front. A test looks at a few numbers.
- What happens if memory runs out.
