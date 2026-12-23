# x25519

The X25519 key exchange of RFC 7748, for TLS 1.3.

## What it promises

- `x25519(scalar, u)` returns exactly `specs.x25519 scalar u`: the scalar is clamped, the top bit of
  `u` is ignored, the Montgomery ladder runs over bits 254 to 0, and the result is the 32
  little-endian bytes of the number below p = 2^255 - 19. The specification puts a `u` of p or more into
  the ladder as it is, like the RFC's pseudocode. The proof shows that reducing it first gives the same result.
- `shared_secret(scalar, peer)` returns `None` exactly when `specs.x25519 scalar peer` is all zeros, and
  otherwise `Some` of it.
- `public_key(scalar)` returns `specs.x25519 scalar specs.base_point`, whose `u` is 9.

All are total: they cannot panic and they terminate, for every input.

## Which one to call

**Use `shared_secret` in a protocol.** For a point of low order, `x25519` returns 32 zeros whatever the scalar
is, as the RFC defines. A peer that sends such a point makes the "secret" known to everyone. TLS 1.3 requires
the handshake to stop then (RFC 8446, section 7.4.2), and `shared_secret` makes that check:

```rattle
let secret = match x25519::shared_secret(&my_scalar, &peer_public_key) {
    Some(secret) => secret,
    None => return Err(Alert::IllegalParameter),
};
```

`x25519` does not check. A caller of it has to call `ct::is_zero`, from the `ct` crate, on the result.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime, and add, subtract, multiply and invert on natural
  numbers modulo p. The inverse of `a` is `a ^ (p - 2)`.
- [specs/Rfc7748.antt](specs/Rfc7748.antt): decoding, encoding and the ladder, with the RFC's names.
- [specs/Held.antt](specs/Held.antt): what the code's words stand for. Only contracts of private
  functions use it.

## Theorems for other crates

[lemmas/Reduction.antt](lemmas/Reduction.antt) can be imported as `Rattle.x25519.specs.Lemmas.Reduction`:

- `scalar_multiply_mod`: `scalar_multiply k u ≡ scalar_multiply k (u % p)`. Reducing the u coordinate modulo p
  first does not change the result.
- The steps of its proof, such as `add_of`, `sub_of` and `mul_of`: a field operation gives the same for operands
  that were reduced first.

## How the code holds a number

A field element is four 64-bit words, and stands for their number modulo p. Any four words are
an element, so there is no bound on a limb beside that of its type, and no invariant to keep.
What is above 2^256 comes back 38 times, because 2^256 = 2p + 38. Each field operation has the contract
"the result's number modulo p is the specification's operation on the operands' numbers".
Only `reduce`, at the end, gives the number below p.

## Checked

- `bazel build //crates/x25519:all` exits 0 with no axioms. No goal is open.
- `bazel test //crates/x25519:x25519_test` passes 28 tests:
  - RFC 7748 section 5.2: both vectors, and 1 and 1,000 iterations. All tests together take about
    4 seconds, so the 1,000 iterations are always run.
  - RFC 7748 section 6.1: both public keys and both shared secrets, the secrets also through `shared_secret`.
  - 19 Wycheproof cases. Nine are low-order inputs that give zeros, and `shared_secret` refuses each. Others
    have a `u` above p, the top bit of `u` set, or both.
- The build refuses each of these broken bodies:
  - `x25519` with its two arguments swapped;
  - `public_key` with the 9 in the last byte;
  - a scalar without bit 254 set;
  - a `u` that keeps its top bit;
  - 121666 in place of 121665;
  - a ladder that is one bit off;
  - a final reduction that is wrong only for multiples of p above 0;
  - `shared_secret` with its check inverted, or that gives the zeros instead of `None`.

## Not proved

- **Timing.** `shared_secret` branches on whether the secret is all zeros, and its answer shows that anyway.
  Otherwise the code has no branch and no index that depends on a secret: swaps and the final reduction use
  masks and carries, and the loops have fixed lengths. This is checked by reading, not by proof.
  In the disassembled test program, the only conditional jumps in this crate's functions were
  loop counters, stack checks and a length check in `load64`. `shared_secret` was inlined into the tests, where
  its branch comes after the call of `ct::is_zero`. That covers one compiler and one set of options.
- **Wiping.** Scalars and intermediate values are not cleared from memory.
- **The curve.** The theorem says that the code computes the RFC's function. It says nothing of the group law,
  of `x25519(a, public_key(b))` being equal to `x25519(b, public_key(a))`, or of security. The tests check the
  equality for the RFC's one example.
- **Speed.** Squaring is multiplication by itself. A squaring of its own would be faster.
