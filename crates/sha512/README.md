# sha512

SHA-512 and SHA-384 (FIPS 180-4), proved equal to a specification written from the standard.

## What it promises

- `digest512(message)` returns exactly `specs.sha512 message`, the 64-byte digest that FIPS 180-4
  defines for that message. `digest384(message)` returns exactly `specs.sha384 message`, 48 bytes.
- `compress(state, block)` replaces the hash value by `specs.compress state block`: the next hash
  value of section 6.4.2, for one 128-byte block. Both digests use it.
- `Sha512` and `Sha384` take a message in pieces. Their models say what they stand for:
  `specs.fed512 m` and `specs.fed384 m` are the states after the bytes `m` have been fed, whatever
  the pieces were. For `Sha512`:
  - `Sha512::new()` returns `specs.fed512 []`: nothing fed yet.
  - `update(bytes)` takes `specs.fed512 m` to `specs.fed512 (m ++ bytes)`, for every `m`.
  - `finish()` on `specs.fed512 m` returns `specs.sha512 m`, for every `m`.
  - `fork(&self)` returns a second computation in the same state. From `specs.fed512 m` one can go on
    twice, with two different endings, and hash the bytes of `m` once.

  `Sha384` says the same with `specs.fed384` and `specs.sha384`. So feeding a message in any pieces
  and finishing gives the digest of the whole message.

All are total: they cannot panic and they terminate. None has a `requires`.

The definitions are in [specs/Lib.antt](specs/Lib.antt), in the order of the standard, with its
section numbers: the word operations (3.2), the six functions (4.1.3), the constants (4.2.3), the
initial hash values (5.3.5 and 5.3.4), padding (5.1.2), parsing (5.2.2), the hash computation
(6.4.2), SHA-512 (6.4) and SHA-384 (6.5). A word is a natural number below 2^64 and a byte is one
below 256. SHA-384 is written as the standard has it: the same computation from another initial hash
value, cut to its first 48 bytes.

## How it is proved

Each function in [src/lib.rt](src/lib.rt) has a contract that names one definition of the
specification, and the proofs go up in layers:

| Code | Equals | Proof |
| --- | --- | --- |
| `ch`, `maj`, the four sigma functions | `specs.ch`, `specs.maj`, `specs.big_sigma0`, ... | [proofs/Lib.antt](proofs/Lib.antt), [proofs/Words.antt](proofs/Words.antt) |
| `schedule` | `specs.schedule 80 block` | [proofs/Schedule.antt](proofs/Schedule.antt) |
| `round`, `rounds`, `compress` | `specs.round`, `specs.rounds 80`, `specs.compress` | [proofs/Rounds.antt](proofs/Rounds.antt) |
| `output` | `specs.word_bytes` | the default tactic |
| `absorb`, `Hasher`, the digests | `specs.Holds`, `specs.fed`, `specs.hash` | [proofs/Stream.antt](proofs/Stream.antt) |

The contracts of `fork`, of the two `update` functions and of the two `finish` functions of `Sha512` and `Sha384`
are left to the default tactic, from those of `Hasher`. The loop invariants are in [proofs/Invariants.antt](proofs/Invariants.antt).

`Hasher` is the private streaming computation under `Sha512` and `Sha384`. Its contracts hold for
every initial hash value, so buffering and padding are proved once. The library's `rotate_right` is
proved equal to the standard's ROTR, `(x >> n) ∨ (x << 64 - n)`, for each of the ten amounts used.

## Limits

- The standard defines the digests for messages below 2^128 bits, which is 2^125 bytes. The count of
  bytes is a `u128`, so all 128 bits of the length field are exact for every such message. The high
  64 bits are computed, not taken to be 0; they are 0 only below 2^61 bytes.
- A slice on 64-bit Linux has a bit length below 2^67, so `digest512` and `digest384` are always
  inside that domain. Only a stream could leave it. From 2^125 bytes on, the bit length wraps, in
  `specs.pad` and in the code, and the result is not SHA-512 or SHA-384. Nothing reports that.
- Timing is not proved. The code has no branch and no table index that depends on a message byte;
  the branches and indexes depend only on how many bytes were fed.
- `absorb` copies one byte at a time. It allocates nothing, and it is slower than a version that
  compresses whole blocks straight from the input.
- Neither `finish` nor the digest functions wipe memory: the buffer and the hash value may stay
  behind. For SHA-384 that includes the 16 bytes that the digest leaves out. `fork` makes a second copy
  of both. The buffer also keeps the bytes of the last full block until others overwrite them.

## Checked

- `bazel build //crates/sha512:all` exits 0 with no axioms.
- `bazel test //crates/sha512:sha512_test` runs 28 tests, 14 for each digest.
  - Eleven for each come from `vectors/hash/sha512.json` and `vectors/hash/sha384.json`: the
    FIPS 180-4 one-block and two-block examples, NIST CAVP short messages of 0, 111, 112, 113, 127
    and 128 bytes, a 1000-byte message, and two streamed in uneven pieces (112 and 1005 bytes).
  - One feeds `abc`, forks, and gets both the one-block and the two-block digest of FIPS 180-4, since
    both messages start with `abc`.
  - One is a 129-byte message. The vector files have none of that length, so its digest is
    computed by two independent implementations, not published.
  - One calls `compress` directly, on the padded block of `abc`, from the initial hash value. For
    SHA-384 the last two of the eight words are computed, since the digest leaves them out.
- Planted bugs, each refused by the build:
  - `compress`: the last bit of K 79 changed, a rotation by 40 for 41, the schedule reading W(t-14)
    for W(t-15).
  - `Sha512::new` and `Sha384::new`: one digit of the initial hash value changed; `Sha384` starting
    from the value of SHA-512.
  - `Sha512::update` feeding its bytes twice; `Sha384::update` dropping them.
  - `Sha512::finish` feeding one more byte first; `Sha384::finish` returning the last 48 bytes.
  - `finish` leaving the high 64 bits of the length field at 0.
  - `digest512` and `digest384` feeding the message twice.
  - `Sha512::fork` and `Sha384::fork` starting again from the initial hash value.

## Not proved

Nothing is left open: the build has no `proved = False`, no `unproved` and no axioms.
