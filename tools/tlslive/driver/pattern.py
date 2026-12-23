"""The bytes of large transfers. The client makes the same ones: see `pattern` in ../client/commands.rs."""


def pattern(count):
    """The byte with the number i is i * 7 + i / 256, modulo 256, so that no two pieces of 256 bytes in a row are equal."""
    block = bytes((i * 7 + i // 256) % 256 for i in range(65536))
    return (block * (count // 65536 + 1))[:count]
