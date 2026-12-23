# aes_gcm

AES-128 and AES-256 on one block (FIPS 197), and AES-GCM with 96-bit nonces and 128-bit tags
(NIST SP 800-38D).

It is meant to be correct and free of secret-dependent branches. It is slow: see Cost.

## What it promises

Each function returns exactly what its definition in `specs/` says. The definitions are written from
the two standards, with their section numbers.

- `aes128_encrypt_block(key, block)` and `aes256_encrypt_block(key, block)` return `specs.aes128` and
  `specs.aes256`: the cipher of FIPS 197, section 5.1.
- `aes128_key_schedule(key)` and `aes256_key_schedule(key)` return `specs.key_expansion` for 4 and for
  8 words (section 5.2): 44 words and 60 words.
- `ghash(h, text)` returns `specs.ghash` (SP 800-38D, section 6.4). The caller has to show that the text
  is whole blocks of 16 bytes: the standard defines no other.
- `seal128` and `seal256(key, nonce, aad, plaintext)` return `specs.seal`: the ciphertext, then its tag
  of 16 bytes (section 7.1).
- `open128` and `open256(key, nonce, aad, sealed)` return `specs.unseal`: the plaintext if the last 16
  bytes are the tag of what is before them, and `None` if not, or if there are fewer than 16 bytes
  (section 7.2). The tag is checked first, and nothing is decrypted if it is wrong. (`open` is a
  reserved word in specifications, hence the other name.)
- `within_limits(aad, plaintext)` is `true` exactly if `seal128` and `seal256` may be called with these
  lengths, `within_open_limits(aad, sealed)` exactly if `open128` and `open256` may be, and
  `is_whole_blocks(size)` exactly if `ghash` may be called with a text of that size.

All are total: they cannot panic and they terminate.

The caller of `seal` has to show that the plaintext has at most 2^36 - 32 bytes, and the associated data
fewer than 2^61 bytes. These are the limits of SP 800-38D, section 5.2.1.1. For `open`, the text may have
16 bytes more, for the tag. The checks above say when the program runs whether a call is allowed.

## The layers

| Layer | Definition | Code | Status |
| --- | --- | --- | --- |
| GF(2^8), inverse, S-box | [specs/Field.antt](specs/Field.antt) | `src/sbox.rt` | proved |
| ShiftRows, MixColumns, AddRoundKey, cipher | [specs/Aes.antt](specs/Aes.antt) | `src/cipher.rt` | proved |
| Key schedules for 4 and 8 words | [specs/Aes.antt](specs/Aes.antt) | `src/cipher.rt` | proved |
| GF(2^128) product | [specs/Gcm.antt](specs/Gcm.antt) | `src/ghash.rt` | proved |
| GHASH | [specs/Gcm.antt](specs/Gcm.antt) | `src/ghash.rt` | proved |
| Counter blocks and GCTR | [specs/Gcm.antt](specs/Gcm.antt) | `src/gcm.rt` | proved |
| Sealing and opening | [specs/Gcm.antt](specs/Gcm.antt) | `src/gcm.rt` | proved |

"Proved" means that the code equals the definition for every input that its `requires` allows, with no
axioms and nothing left open.

[specs/Circuit.antt](specs/Circuit.antt) has the steps of the S-box circuit, so that the contracts of
the private functions can name them. They come from no standard. What `src/sbox.rt` promises in the end
is the S-box of `specs/Field.antt`, which is the inverse and then the affine map.

## Theorems for other crates

[lemmas/Opening.antt](lemmas/Opening.antt) can be imported as `Rattle.aes_gcm.specs.Lemmas.Opening`.
These hold for any function in the place of the block cipher, and for all lists, with no condition on
lengths other than those named:

- `unseal-seal`: opening what was sealed, with the same key, nonce and associated data, gives the
  plaintext back.
- `unseal-refuses`: if the 16 bytes that came are not the tag of the ciphertext, the result is `None`.
- `unseal-short`: fewer than 16 bytes give `None`.
- `unseal-sealed`: whatever opens to a plaintext is exactly what `seal` makes of that plaintext. So no
  other text opens to it.
- `length-tag`: a tag has 16 bytes.
- `encrypt-twice`: encrypting twice gives the text back.

[lemmas/Table.antt](lemmas/Table.antt) has the S-box table of FIPS 197 as it is printed. `sbox-table`
proves that the computed S-box equals it for all 256 bytes, and `inverse-is` that the inverse is one.

## How it is built

- The S-box is a circuit of `^` and `&` on 16 bytes at once, with one bit of each byte in each of eight
  `u128` numbers. It inverts in GF((2^4)^2). There is no table.
- MixColumns doubles a byte with a shift and a xor with a mask made from the top bit, not with a branch.
- The product in GF(2^128) is algorithm 1 of the standard: always 128 steps of a shift and a xor
  with a mask made from one bit.
- Both masks pass through `std::hint::black_box`, so the compiler can't learn that a mask has only two
  values. `black_box` changes no value, and the proofs use just that.
- `seal` and `open` copy the associated data and the ciphertext once, to lay out what the tag covers.
- `open` compares the tags with `ct::equal`, which always reads all 16 bytes.

## Cost

One text of 64 KiB with 20 bytes of associated data, built with `o3`, on an x86-64 build that ran under
emulation on an ARM laptop. Each number is the middle one of seven rounds, and single rounds differed by
up to about 40%, so take it as a rough size. The three columns ran in turns:

| Function | No barrier (`(b >> 7) * 0x1b`, own comparison) | Barrier in `double` and `ct::equal` only | As it is, with the barrier in `select` too |
| --- | --- | --- | --- |
| `seal128` | 2.8 ms (22 MiB/s) | 2.7 ms (23 MiB/s) | 3.1 ms (20 MiB/s) |
| `seal256` | 3.5 ms (18 MiB/s) | 3.5 ms (18 MiB/s) | 3.9 ms (16 MiB/s) |
| `ghash` | 0.59 ms (105 MiB/s) | 0.56 ms (112 MiB/s) | 0.91 ms (68 MiB/s) |

The barrier in `double` and the comparison cost nothing that could be measured. The barrier in `select`
makes GHASH take about 60% longer and `seal` about 12% longer: the mask goes through memory, and the loop
is no longer unrolled. A second build, without this barrier, was read too: its GHASH, on its own and
inlined into `tag`, had no conditional jump or move on a secret either. The barrier is kept as the safer
form, and it can be taken out if the speed matters more.

A processor's own AES instructions are far faster. Most of the time goes to the block cipher, whose
S-box circuit runs once for each round of each block. Each call of `seal` or `open` also makes the key
schedule again.

## Checked

- `bazel build //crates/aes_gcm:all` exits 0 with no axioms.
- `bazel test //crates/aes_gcm:aes_gcm_test` runs 61 tests:
  - every case of `vectors/aes/aes128-block.json` (33) and `aes256-block.json` (25);
  - every case of `vectors/aes/aes-gcm.json` (112), of which 50 have to be refused. All have nonces of 96
    bits. Two, `nist-gcm-aes128-ex6` and `nist-gcm-aes256-ex6`, have tags of 12 bytes. The tests compare
    those with the start of what `seal` makes. `open` takes only whole tags, so they don't cover it;
  - 38 cases of `vectors/wycheproof/aes_gcm_test.json`, with empty plaintexts, associated data alone
    and changed tags. The refused cases there with 96-bit nonces change only the tag;
  - 28 changes to two of those cases, in `src/tests/changed.rt`: another key, nonce, associated data or
    ciphertext, or too few bytes. These are handwritten, and not published cases;
  - the key schedules of FIPS 197, appendix A.1 and A.3: the first and last words of the key, and the
    first and last words made;
  - one published value of GHASH, two handwritten ones from algorithm 2 (no block, and `H` = 0), and
    the handwritten edges of the three checks.
- The build refuses each of these broken bodies:
  - `aes128_encrypt_block` that encrypts the key in the place of the block, and `aes256_encrypt_block`
    that encrypts zeros;
  - `aes128_key_schedule` and `aes256_key_schedule` that expand a key of zeros;
  - `ghash` that starts from 1, that reduces with another constant, or whose product takes 127 steps;
  - `seal128`, `seal256`, `open128` and `open256` that use a nonce of zeros;
  - sealing that counts from 1 and not from 2, or leaves the associated data out of the tag;
  - opening that answers a wrong tag with an empty text;
  - opening that compares the tag with the first 16 bytes of the input, and `double` with the
    complement of its mask;
  - `within_limits` and `within_open_limits` that allow one byte more, and `is_whole_blocks` for blocks
    of 8 bytes.

## Not proved

- **Security.** Nothing here says that AES is hard to predict or that a tag is hard to forge.
- **Fresh nonces.** Sealing twice with the same key and nonce breaks AES-GCM: it shows the xor of the two
  plaintexts, and lets others forge tags. The caller has to prevent it, and has to limit how many texts
  one key seals.
- **Timing.** The source has no branch and no index that depends on the key, the text, the state of GHASH
  or a tag, except one: `open` returns early, without decrypting, if the whole comparison of the tags
  says no. The caller sees that answer anyway. `open` also returns early for fewer than 16 bytes. Other
  branches and indexes depend on lengths, on the key size and on counters. All of this is a property of
  how the source is written, and the contracts don't cover it.

  The machine code of one build was read by hand: a program built with `o3`, without `whole_program`,
  that called `seal128`, `open128`, `seal256`, `open256` and `ghash` with inputs hidden by `black_box`.
  Read were the functions of this crate and `ct::equal`, with what was inlined into them, and the program
  itself, into which `seal128` and `seal256` were inlined.
  - The conditional jumps, moves and sets depend on lengths and capacities, loop counters, the key size
    and the number of a word in the key schedule, the state of the allocator, the stack limit, and the
    one answer about the tag.
  - In GHASH there is also a conditional move inside each shift of `x` by `127 - i`. It depends on the
    step number `i`, not on `x`.
  - The S-box circuit has no conditional jump or move at all. `double` and `select` became shifts,
    negations and `and`.
  - `ct::equal` was not inlined. Its loops end on counts alone, so it does not stop at the first
    difference, and there is no call to `memcmp`.
  - The only division instruction, in the key schedule, divides a constant by the key size in words.

  An earlier version took the lowest bit with `x % 2`, which one build made a division of secret
  numbers, so `low_bit` masks it. Default builds, `whole_program` builds and other compiler versions were
  not read for this version and may differ. How long single instructions take on a processor was not
  checked, and no timing was measured for leaks. So this is not a claim that the crate runs in constant
  time.
- **Wiping.** Keys, key schedules and key streams are not erased from memory after use.
- **Other forms.** Nonces of other lengths, tags shorter than 16 bytes, AES-192 and the inverse cipher
  are not here.
