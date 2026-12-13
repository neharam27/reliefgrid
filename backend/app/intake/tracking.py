"""Short codes people can read out over the phone, such as RG-7KQ2M9XA."""

import secrets

# Crockford base32: no I, L, O or U, so nothing is mistaken for 1, 0 or a word.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_LENGTH = 8


def tracking_code_from_bytes(raw: bytes) -> str:
    value = int.from_bytes(raw[:5])  # 40 bits, exactly eight base32 characters
    characters = [ALPHABET[(value >> (5 * index)) & 31] for index in range(_LENGTH)]
    return "RG-" + "".join(reversed(characters))


def new_tracking_code() -> str:
    return tracking_code_from_bytes(secrets.token_bytes(5))
