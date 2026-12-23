"""Literal values for the handwritten probes. They are not published vectors: OpenSSL made them
(through Python's `cryptography` package) from a key that is the bytes 0 to 31, a second key 32 to
63, the nonce 0 to 11, the associated data "aad" and the message "vecrun probe". The RSA key was
random, and its private part was not kept."""

MESSAGE = b"vecrun probe".hex()
CHACHA20 = "ff9e6b725c798530c5ec5d96"
POLY1305 = "c9059157849fb78d9904d817ce9f7143"
AEAD_SEALED = "ff9e6b725c798530c5ec5d96ca5da18deebea063c4e9c3facfeee4f4"
GCM128_SEALED = "e509c4bc1375d72439bd03efa41300164729e41da2d9f25543047275"
GCM256_SEALED = "3167b569b08be26bff2ef5ee88084c5d7b1cdaa1abbc6956da8fbf4d"
AES128_BLOCK = "07feef74e1d5036e900eee118e949293"
AES256_BLOCK = "e9c3ef8ab23453e6f0749cd636e7a88e"
X25519_PEER = "358072d6365880d1aeea329adf9121383851ed21a28e3b75e965d0d2cd166254"
X25519_SHARED = "9663aa1da97e848a914a436d04163dfbb89178f107f1b5b77ed3854203382854"

ED_PUBLIC = "03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc8664125531b8"
ED_SIGNATURE = (
    "99da533a74b81d7ba0ec98c44941b4ac3f6cc211855c86c76a07630aba9c079d"
    "74de772b8d0b42156655e781a558d60e93a55eafe7fc716362cab3339100f705"
)
# The neutral point as a key, and as R with S = 0. It fits every message by RFC 8032's equation
# (crates/ed25519/README.md), so `verify` accepts and `verify_strict` must refuse.
ED_SMALL_ORDER = "01" + "00" * 31
ED_SMALL_SIGNATURE = ED_SMALL_ORDER + "00" * 32

P256_PUBLIC = (
    "047a593180860c4037c83c12749845c8ee1424dd297fadcb895e358255d2c7d2b2"
    "a8ca25580f2626fe579062ff1b99ff91c24a0da06fb32b5be20148c9249f5650"
)
P256_DER = (
    "3045022017b43b29c0e65f17b79c56b072a35f5411f510afd2f774576f1687ee9f748abf022100"
    "81aa770ec5a7745e24e59815d001634d127e0144fa0aa2b8d05bd3bd046c9b5e"
)
P256_RS = (
    "17b43b29c0e65f17b79c56b072a35f5411f510afd2f774576f1687ee9f748abf"
    "81aa770ec5a7745e24e59815d001634d127e0144fa0aa2b8d05bd3bd046c9b5e"
)
# The shared secret of the second private key and P256_PUBLIC.
P256_SHARED = "3bf93df2bbc3bbfc82a8afc49bf6025f85a9619bb95617a7f63f72c67306a77c"

# P-384: the first key is the bytes 0 to 47, the second 48 to 95. The signatures are over SHA-384,
# but for P384_SHA1_RS, which is over SHA-1: a digest shorter than the order.
P384_PUBLIC = (
    "04e62a3a94e407b16bff82947b56a30380269da64a130371cb641501d9b90b226a93d2e8c059b265"
    "30f025bd8d83d55613cc96e994d700581e2d9785cb2974e5e0a0937e71f09c7b51178b40cadb28e1"
    "444e387b9c2b967add040b087157c39836"
)
P384_DER = (
    "3065023100de81b22793a1ebdd833165d1536d98db1249c927ef2f1d72313f574d666b9a3fd74873"
    "e209aba0459c2a2eba8cd4eeb9023023d99189912d81744a6db6b49dbded6ef2e367241792ac9a67"
    "3a6b39e9839e67fb0c95dfca8188e53700cf3700d30401"
)
P384_RS = (
    "de81b22793a1ebdd833165d1536d98db1249c927ef2f1d72313f574d666b9a3fd74873e209aba045"
    "9c2a2eba8cd4eeb923d99189912d81744a6db6b49dbded6ef2e367241792ac9a673a6b39e9839e67"
    "fb0c95dfca8188e53700cf3700d30401"
)
P384_SHA1_RS = (
    "46b8232a8ba47b34e4d6013c0a311f3b07f70a717c1a4863cbe571ca667af51294dd3c4562ff4dff"
    "0b15bef72a0f6eba507525ba14cbb795ab4fd25fb2af68f0268922fa0a7afa2f0ac6660ad2681168"
    "52ee614cd43265c6e19ef36d2bfdd782"
)
# The shared secret of the second private key and P384_PUBLIC.
P384_SHARED = (
    "b85cacb5031be94aa170646a604994c2918dd1e4f431b63e8929cd2de34da6ddba6de32b45caab76"
    "c03e537e60bc4007"
)

RSA_N = (
    "cfa6db94bfd64a4eaa23cf437fe2ffeb2092cd45ea88103d35cce8ee6ae7d3e6"
    "ec596ff0847e0b4bcc99341bfe0c97c21beef138bedf304331cbdc9fe6861fe3"
    "205fc5e36d85e92e1f6f7493a92455b2e4ee3a3e61adc83f20fa3405a09d37c2"
    "c2ca34d302e0e1bfc62354a6354616778b786a51d6b5b4c494cd9d409e250b49"
    "e1a529b7d1fb261312d62f777861e85833a2d5392d269cc0d2fa74498ca76463"
    "cda33e680245135453bca97617f4a5ceaffaeeaf021b1ab581fb23b2c6f2ae0f"
    "090d7aee225fa7e7bbdaacd7518852df5473f253366dad8e31c511f3681d6c3c"
    "916b40921206f97c0c4b170e3f3916249d670f12074b08652435db98c2752cbd"
)
RSA_E = "010001"
RSA_PKCS1 = (
    "8c9bfef3d5e4d0a88231993b1c1434e6ef4bbe688e41bcb8af432d91f424be37"
    "f2415e1cdf85491384edef3d339c18a9b2b1ff366292f9fc393ff45d4a09b6da"
    "5c03baf71510a2fcbb6895a719bee5b8f83a354020edf365982c41d19dcffbda"
    "be5649c8b371bc36088441b732c2de25e78fd8a3b434a84a573b0033ffebada7"
    "e25b65b90847663511fc0a7ddbedf3e99b383a95933aead73aae8d5f4aa73847"
    "a7b6c79eaa9b6ff384da00c3e2f609af09a975e0cc9e46eb3f815781760dc1c6"
    "a69d5f6fef2e49c0f6478eb98228af891256c29c788c85d2e23955381a4a5db0"
    "582e7f841046f3f44c81afb75396c4726ef94da1c285e2bd659f17dc38ff5ab5"
)
RSA_PSS = (
    "c0b129c8c98ca8d94422acc142c7693353c7cf332a1965358a795f41745ab85b"
    "1fa8a300781df85d50aab0277844bbc1f81700282bff0448a76aa92b2d4533d8"
    "ac2ec18a374eff17f24845567e8785d8531414b1eaeaa93d926ecd561091a7ca"
    "21b73c144eb1ff0df4059a564fc02fdcf424276b1e409603b4733d3dda56cd95"
    "8fafb93773bcd3b332ffe57d1bda21777a2fb928d66b9b15804b242cc98fbc77"
    "403d4e332857fd0e5ec12e9f95bf3d04fe99ffe7dfe0df46f58c698337e525b8"
    "0c39f1efbdc8e9dd80b39df972f0e5cf9eff0fb4836c5c5d3a10d1f09e78c793"
    "59f5e79d1f28d7b4ded6bdc5790f3447b1fdbe60bbc5ddf76c5eb276263da8d9"
)
