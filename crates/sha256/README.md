# sha256

SHA-256 (FIPS 180-4), proved equal to a specification written from the standard.

## What it promises

- `digest(message)` returns exactly `specs.sha256 message`: the 32-byte digest that FIPS 180-4
  defines for that message, if it is below 2^61 bytes (see Limits).
- `compress(state, block)` replaces the hash value by `specs.compress state block`: the next hash
  value of section 6.2.2, for one 64-byte block.
- `Sha256` takes a message in pieces. Its model says what it stands for: `specs.fed m` is the
  state after the bytes `m` have been fed, whatever the pieces were.
  - `Sha256::new()` returns `specs.fed []`: nothing fed yet.
  - `update(bytes)` takes `specs.fed m` to `specs.fed (m ++ bytes)`, for every `m`.
  - `finish()` on `specs.fed m` returns `specs.sha256 m`, for every `m`.
  - `fork(&self)` returns a second computation in the same state. From `specs.fed m` one can go on twice,
    with two different endings, and hash the bytes of `m` once.

  So feeding a message in any pieces and finishing gives the digest of the whole message.
  `digest` is written this way, and its contract is proved from these three.

All are total: they cannot panic and they terminate. None has a `requires`.

The definitions are in [specs/Lib.antt](specs/Lib.antt), in the order of the standard, with its
section numbers: the word operations (3.2), the six functions (4.1.2), the constants (4.2.2),
padding (5.1.1), parsing (5.2.1), the initial hash value (5.3.3) and the hash computation (6.2.2).
A word is a natural number below 2^32 and a byte is one below 256. The last part of that file
defines `fed`: the hash value over the whole blocks of `m`, the bytes of `m` after its last whole
block, and the length of `m` modulo 2^64.

## How it is proved

Each function in [src/lib.rt](src/lib.rt) has a contract that names one definition of the
specification, and the proofs go up in layers:

| Code | Equals | Proof |
| --- | --- | --- |
| `ch`, `maj`, the four sigma functions | `specs.ch`, `specs.maj`, `specs.big_sigma0`, ... | [proofs/Lib.antt](proofs/Lib.antt), [proofs/Words.antt](proofs/Words.antt) |
| `schedule` | `specs.schedule 64 block` | [proofs/Schedule.antt](proofs/Schedule.antt) |
| `round`, `rounds`, `compress` | `specs.round`, `specs.rounds 64`, `specs.compress` | [proofs/Rounds.antt](proofs/Rounds.antt) |
| `output` | `specs.word_bytes` | the default tactic |
| `absorb`, `new`, `finish`, `digest` | `specs.Holds`, `specs.fed`, `specs.sha256` | [proofs/Stream.antt](proofs/Stream.antt) |
| `update` | `specs.fed` | the default tactic, from the contract of `absorb` |
| `fork` | the state it is given | the default tactic |

The loop invariants are in [proofs/Invariants.antt](proofs/Invariants.antt).

The one piece of bit arithmetic is the rotation. The specification writes ROTR as the standard
does, `(x >> n) ∨ (x << 32 - n)`, and `proofs/Words.antt` proves that the library's
`rotate_right` equals it for each of the ten amounts that SHA-256 uses.

`absorb` is the private function under `update` and `finish`. It moves bytes into a 64-byte
buffer and compresses each time the buffer fills. `finish` feeds the padding of section 5.1.1
through it: the byte `0x80`, the zero bytes, then the bit length as 8 bytes.

## Limits

- The standard defines the digest for messages below 2^64 bits, which is 2^61 bytes. The bit length
  wraps at 2^61 bytes, in `specs.pad` and in the code: both keep its low 64 bits. The contracts hold
  for every length against that specification, but for a message of 2^61 bytes or more the result is
  not SHA-256. Nothing reports that.
- Timing is not proved. The code has no branch and no table index that depends on a message
  byte; the branches and indexes depend only on how many bytes were fed.
- `absorb` copies one byte at a time. It allocates nothing, and it is slower than a version that
  compresses whole blocks straight from the input.
- `finish` does not wipe the buffer or the hash value, and neither does `digest`. `fork` makes a second copy of
  both. The buffer also keeps the bytes of the last full block until others overwrite them. Nothing is promised about what stays in
  memory.

## Checked

- `bazel build //crates/sha256:all` exits 0 with no axioms.
- `bazel test //crates/sha256:sha256_test` runs 17 tests.
  - Thirteen take cases from `vectors/hash/sha256.json`. Nine use `digest`: the FIPS 180-4 one-block
    and two-block examples, NIST CAVP short messages of 0, 55, 56, 57, 63 and 64 bytes, and a
    1000-byte message. Four use `Sha256` with the message in pieces, one of them 1005 bytes long.
  - One feeds `abc`, forks, and gets both the one-block and the two-block digest of FIPS 180-4, since both
    messages start with `abc`.
  - Two take cases from `vectors/hash/sha256-extra.json`: the one million `a` of FIPS 180-2, in 1000
    pieces, and a 65-byte message. The 65-byte digest is computed, not published.
  - One calls `compress` directly, on the padded block of `abc`, from the initial hash value.
- Planted bugs, each refused by the build:
  - `compress` storing two words in swapped order; the schedule reading W(t-14) for W(t-15).
  - `Sha256::new` starting the byte count at 1; `fork` starting it at 0.
  - `update` not counting the bytes; `absorb` dropping a full block without compressing it,
    compressing one byte early, or leaving the count of waiting bytes at 1 after a full block.
  - `finish` writing one zero byte too many, writing the byte count for the bit count, or
    starting the padding with `0x81`.
  - `digest` not feeding the message, or feeding it twice; `output` swapping two digest bytes.

## Not proved

Nothing is left open: the build has no `proved = False`, no `unproved` and no axioms.
