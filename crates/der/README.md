# der

A proved, strict reader for ASN.1 DER (ITU-T X.690, sections 8, 10 and 11). It is made for X.509
certificates (RFC 5280), ECDSA signature values, RSA public keys and SubjectPublicKeyInfo, which come from
people who may want two readers to disagree. So it accepts the one encoding that DER allows for a value, and
nothing else. There is no BER mode.

The specification is in `specs/`, and it is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Elements.antt](specs/Elements.antt) | tags, lengths, and `encode_tlv`, which writes one element |
| [Contents.antt](specs/Contents.antt) | the contents of numbers, bit strings, identifiers and strings |
| [Time.antt](specs/Time.antt) | the two forms of a time, and the seconds that they stand for |
| [Ordering.antt](specs/Ordering.antt) | the order of a SET OF |

## What it promises

Each reader takes the bytes from here on. It returns what the next element holds and the bytes after it.
Nothing is copied, and the results are parts of the input: the borrowed types of the signatures say so, while
the contracts speak about contents. Every function is total: it ends on every input and cannot panic.

Every contract has the same shape, `specs.Exactly Right result`:

- `Some(x)` means that `x` is right.
- `None` means that no answer would have been right. So nothing valid is refused.

What is right is always said by writing. `Tlv input tag value rest` holds if the tag is allowed, the value has
less than 2^24 bytes, and `input ≡ encode_tlv tag value ++ rest`.

| Function | What it reads |
| --- | --- |
| `read_tlv(input)` | any element: its tag, its value and the rest. It doesn't check that the value fits the tag |
| `expect(input, tag)` | an element with this tag |
| `read_all(input, tag)` | the same, if nothing follows it |
| `read_element(input)` | an element with its own tag and length, for the bytes that a signature covers |
| `is_next(input, tag)` | whether the next byte is `tag`, for optional elements |
| `sequence`, `set` | the elements inside, as one input |
| `set_of` | a SET OF: whole elements in ascending order |
| `context(input, number, constructed)` | the value under the tag [number], for 0 to 30. It doesn't check that value |
| `explicit(input, number)` | the one element that the explicit tag [number] is around |
| `boolean` | a `bool` |
| `integer` | the bytes in two's complement |
| `unsigned` | a number from 0 up, without the leading zero byte. Zero gives an empty slice |
| `null` | what follows a NULL |
| `bit_string` | the count of unused bits and the bytes |
| `octet_aligned` | the bytes of a BIT STRING without unused bits, such as a key or a signature |
| `named_bits` | like `bit_string`, for types whose bits have names, such as KeyUsage |
| `object_identifier` | the raw contents, to compare with those of a known identifier |
| `octet_string` | the bytes |
| `utf8_string`, `printable_string`, `ia5_string` | the bytes of the text |
| `utc_time`, `generalized_time` | the seconds since the start of the year 0. Take away `UNIX_EPOCH` to count from 1970 |
| `time` | the Time of RFC 5280: UTCTime up to 2049, and GeneralizedTime only from 2050 on |
| `two_integers(input)` | a SEQUENCE of two INTEGERs from 0 up, and nothing else: ECDSA-Sig-Value and RSAPublicKey |

An implicit tag, as `context` reads it, hides the type of its value. These checks say if a value fits a type:

| Function | Whether these are the contents of |
| --- | --- |
| `is_integer(value)` | an INTEGER |
| `is_bit_string(unused, bytes)`, `is_named_bits(unused, bytes)` | a BIT STRING, given its first byte and the others |
| `is_object_identifier(value)` | an OBJECT IDENTIFIER |
| `all_printable(text)`, `all_ascii(text)` | a PrintableString, an IA5String |
| `utf8::validate(text)`, in the crate `utf8` | a UTF8String |

There is no such check for a BOOLEAN or a time under an implicit tag. A BOOLEAN is the one byte 0x00 or 0xFF.

## What is accepted

| Part | Accepted | Refused |
| --- | --- | --- |
| Tag | one byte, with a number from 0 to 30 | 0x1F and every other tag of several bytes |
| Universal tag | primitive or constructed, as DER demands for the type | the other form, and the reserved numbers 0 and 15 |
| Length | below 2^24, in as few bytes as it fits | 0x80 (indefinite), a longer form than needed, 2^24 or more, past the end |
| BOOLEAN | 0x00 and 0xFF | any other byte |
| INTEGER | at least one byte | a first byte that could be left out |
| `unsigned` | numbers from 0 up | negative numbers |
| NULL | no contents | any contents |
| BIT STRING | 0 to 7 unused bits, all zero | an unused bit that is set, and unused bits in an empty string |
| `named_bits` | the same, and the last bit is set | zeros at the end |
| OBJECT IDENTIFIER | whole numbers in base 128 | no contents, a number that starts with 0x80, a cut number |
| PrintableString | letters, digits, space and `'()+,-./:=?` | any other byte, also `*`, `@` and `&` |
| IA5String | bytes below 128, also 0 | bytes from 128 up |
| UTF8String | valid UTF-8, also with zero characters | anything else |
| UTCTime | `YYMMDDHHMMSSZ`, for 1950 to 2049 | no seconds, fractions, offsets |
| GeneralizedTime | `YYYYMMDDHHMMSSZ` | no seconds, fractions, offsets |
| Dates | days that exist in the Gregorian calendar | second 60 (leap seconds), hour 24 |

The limit of 2^24 bytes and the refusal of leap seconds are choices of this crate, not rules of DER.

A NUL byte in an IA5String or a UTF8String is accepted, because DER accepts it. If you compare names, compare
whole slices.

## What was checked

Every goal of every function is proved, without axioms. For each public function, a wrong version (another
constant, or two results swapped) was built, and the proof refused it.

These theorems follow from the specification, and are in `lemmas/` for other crates to use:

- `tlv-unique`: some bytes have at most one reading. This is the theorem with content: it rests on the length
  encoding being one-to-one below 2^24.
- `tlv-encodes` (what was read writes back to the same bytes) and `encoded-reads` (what is written can be
  read) follow directly from how a reading is defined.
- `is_tag-byte`: a tag is below 256.
- `element-unique`: no element is the start of a longer one.
- `unsigned-value`: the leading zero byte doesn't change the number.
- `unsigned-unique`: two magnitudes with the same contents are the same.
- `unsigned-is-integer` and `unsigned-not-negative`: `unsigned` reads shortest INTEGERs that aren't negative.
- `days_in_years_closed`: the quick count of days is the sum over the years.
- `unix-epoch`: 1970 starts at `UNIX_EPOCH`.
- `utc-unique` and `generalized-unique`: a text stands for at most one time.

The tests cite their sources: examples from X.690, 42 signatures from the Wycheproof set for ECDSA with P-256 (38
of them are to be refused), public keys, and a whole certificate from RFC 8448 that is walked field by field. The
cases for SET OF and for broken lengths are made by hand from the text of X.690.

## What was not checked

- That `specs/` says what X.690 means. It was compared by hand and by the tests.
- `read_tlv`, `expect`, `sequence`, `set`, `context` and `octet_string` don't look inside the value, `explicit`
  only sees that one element is there, and `set_of` checks only each element's framing and the ascending order.
  So `31 04 02 02 00 00`, a SET OF that holds a longer INTEGER than needed, is accepted. Callers must still read
  each element with its typed reader.
  A strict reader of a certificate has to read each field with the reader or the check for its type, and has to
  see that nothing is left over.
- That a field with its DEFAULT value was left out (section 11.5), as `cA FALSE` in BasicConstraints must be. No
  reader can know this without the type, so the caller has to refuse it.
- The order of a plain SET (section 10.3). `set` doesn't check any order, and `set_of` checks that of a SET OF.
- `bit_string` accepts zeros at the end, which are right unless the bits have names.
- The range of a number. `two_integers` accepts zero, and an r or s that is too large for the curve.
- The first two numbers of an OBJECT IDENTIFIER and its dotted form.

## Limits on use

- **Nesting**: no function here calls itself. The value of a SEQUENCE is a new input, so your code bounds the
  depth. `explicit`, `set_of` and `two_integers` look one level down, and no reader looks further.
- **Timing**: the code branches on the bytes and returns at the first fault. Don't read secrets, such as
  private keys, where someone can measure the time.
- **Target**: x86-64 Linux only, like the rest of the repository.
