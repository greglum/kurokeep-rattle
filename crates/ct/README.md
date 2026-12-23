# ct

Comparisons of bytes that do not branch on what the bytes are. Use them for tags, digests, keys and
shared secrets.

## What it promises

- `equal(left, right)` returns `true` exactly when the two byte strings are equal, in their lengths
  and in every byte. Its contract is `(result ≡ true) ↔ (left.now ≡ right.now)`.
- `is_zero(bytes)` returns `true` exactly when every byte is 0, for any length. So it is `true` for
  an empty string. The definition is `all_zero`, in [specs/Lib.antt](specs/Lib.antt).

Both are total: they cannot panic and they terminate.

## What it does not promise

- **Timing is not proved.** The contracts cover the answers only. `equal` always reads as many bytes
  as the shorter string has, and `is_zero` reads every byte. Neither stops early, and neither has a branch
  or an index that depends on a byte. Two things ask the compiler to keep it so:
  - The collected bits go through `std::hint::black_box` before they are compared with 0. So the compiler
    can't use that only "0 or not" matters to turn the loop into one that stops early.
  - Both functions are `#[inline(never)]`, so what a caller knows of the bytes or the answer stays outside.

  They are requests to the compiler, and no theorem says that it honors them.
- **Lengths are not hidden.** The time depends on them.
- **The answer is not hidden.** A caller that branches on it shows it.

## Checked

- `bazel build //crates/ct:all` exits 0 with no axioms. No goal is open.
- `bazel test //crates/ct:ct_test` runs 5 handwritten tests. No published vectors exist for these two.
- The build refuses each of these broken bodies: `equal` or `is_zero` with `^=` in place of `|=`,
  `equal` that compares the lengths with `<=`, and `equal` that accepts a collected 1.
- Timing, by reading the source and the disassembled test program:
  - Each function has two conditional jumps for its loop, which compare the counter with the length, and one
    that checks the stack. None depends on a byte.
  - After the loop the collected bits are passed to `black_box`, which is a real call there. The answer is then
    made with `test` and `sete`, without a jump.
  - The callers in the `kdf` and `x25519` test programs reach `equal` and `is_zero` by `call`.

  That covers one compiler and one set of options. Other builds may differ.
