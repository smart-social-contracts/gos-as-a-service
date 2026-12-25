"""Whether a text is a principal in its canonical text form: the only form the installer writes into Candid text.

Plain Python: the canister's Principal keeps the text it is given and reads it back unchanged, and its Python can
neither decode base32 nor compute a CRC-32 through binascii.
"""

_BASE32_ALPHABET = "abcdefghijklmnopqrstuvwxyz234567"


def _crc32(data: bytes) -> int:
    """The CRC-32 (IEEE) of ``data``."""
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xEDB88320 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def is_canonical_principal(text) -> bool:
    """True when ``text`` is the base32 of a CRC-32 and at most 29 bytes, in groups of five lowercase letters and
    digits joined by dashes: the text a principal reads back as."""
    if not isinstance(text, str) or not text or len(text) > 63:
        return False
    raw = text.replace("-", "")
    if not raw or any(ch not in _BASE32_ALPHABET for ch in raw):
        return False
    value = bits = 0
    data = bytearray()
    for ch in raw:
        value = ((value << 5) | _BASE32_ALPHABET.index(ch)) & 0x1FFF
        bits += 5
        if bits >= 8:
            bits -= 8
            data.append((value >> bits) & 0xFF)
    if not 4 <= len(data) <= 33 or int.from_bytes(bytes(data[:4]), "big") != _crc32(
        bytes(data[4:])
    ):
        return False
    value = bits = 0
    encoded = []
    for byte in data:
        value = ((value << 8) | byte) & 0x1FFF
        bits += 8
        while bits >= 5:
            bits -= 5
            encoded.append(_BASE32_ALPHABET[(value >> bits) & 31])
    if bits:
        encoded.append(_BASE32_ALPHABET[(value << (5 - bits)) & 31])
    encoded = "".join(encoded)
    return "-".join(encoded[k : k + 5] for k in range(0, len(encoded), 5)) == text
