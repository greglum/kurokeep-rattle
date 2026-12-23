# random

Cryptographic random bytes from the Linux kernel, for key shares, nonces, session tokens and
identifiers. x86-64 Linux only.

## Using it

```rust
let nonce: [u8; 12] = random::array()?;
let token: [u8; 32] = random::array()?;
random::fill(buffer)?;
```

- Always check the result. After an error a buffer may be partly written: throw it away, and do
  not fall back to another source.
- Draw each nonce, key or token when it is needed. Do not keep a pool of bytes in the process.
- A random 12-byte nonce can repeat. Keep the number of messages under one key within the limit
  of the cipher (for AES-GCM, about 2^32).
- A call may block early in boot, until the kernel's generator has been initialized.
- These functions do system calls, so only unconfined code can call them.

## What it does

`fill` asks the kernel with `getrandom` and flags 0 until the whole buffer is written:

| Reply | What happens |
| --- | --- |
| a count of at least 1, no more than the room left | those bytes are kept, and the rest is asked for |
| error 4 (interrupted), or 0 bytes | ask again. After 128 such replies in one fill, the next is `Error::Stalled` |
| any other error | `Error::Refused` with the negated error number, at once |
| a count larger than the room left | `Error::Overrun` |

An empty buffer makes no call. There is no other source: no `/dev/urandom`, no clock, no address.

## What is proved

`fill_from`, the loop, is total: it does not panic and it ends, whatever the source answers,
given that each read returns. It is generic over `Source`. Its contract says, for each of its four
results, that there is a chain of reads from the source's first state to its last on which
`specs.run` gives that result. So:

- `Ok` means the buffer is exactly the bytes that the replies gave, in order (from each, as many
  as it answered), and they add up to the whole buffer. No read followed once it was full.
- Each error is tied to its cause, and no read followed it.

The proof holds for any source, with whatever the source says of its own reads (`Said`). So the
loop cannot make up a reply or change a byte after a source wrote it.

## What is not proved

- That the kernel's bytes are random. Nothing can prove that here.
- Anything about what the kernel writes. `Kernel` says nothing of its own reads, so the contract
  taken at `Kernel` alone tells a caller nothing about the bytes. What carries over is that the
  same code was proved for every source, including sources that say exactly what they wrote.
- That `Kernel::read` is one `getrandom` call with flags 0. Read it in `src/os.rt`: its body is
  one line.
- `fill` and `array` are unconfined and have no contracts of their own. They pass the kernel to
  the proved loop.
- That `getrandom` returns. A blocked call blocks the caller.
- Constant time. The loop branches on the replies, never on the bytes.

## Threats

- **Fork and threads.** The crate keeps no buffer and no state, so a fork or a second thread has
  nothing to duplicate. Keeping the kernel's generator safe across `fork` is the kernel's job.
- **A missing system call** (an old kernel or a filter that refuses it) is an error, not a reason
  to use something weaker.
- **Memory.** Bytes are written straight into the caller's buffer. The crate does not wipe them.

## What was checked

- `bazel build //crates/random:all` passes with no axiom, and `bazel test` passes.
- Taking a short read as the whole rest (`filled += wanted`) fails the build.
- Allowing 129 empty replies where the spec says 128 fails the build.

`fill` and `array` have no contracts, so there is no break check for them.

## Tests

`src/tests.rt` runs the loop against fake sources (short replies, interruptions, hard errors, a
source that gives nothing forever, the limit of 128) and then the kernel: sizes 0, 1, 32, 256 and
100,000, two 32-byte draws that differ, and a smoke test that a 100,000-byte draw has every byte
value. The last two are smoke tests, not evidence of randomness.
