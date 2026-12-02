"""Versioned tiny Radio Arcade CQ carried inside Ragtime's App 1 Hands frame.

Only the requested game ID is not already present in Ragtime metadata.
This format is *not* a standalone Data2G or Radio Arcade v6 frame.
"""
from __future__ import annotations

# Deliberately invalid as a v6 envelope (three bytes instead of >= 19).
# 0xfc = compact-Ragtime-CQ family; 0x01 = version 1.
CQ_MAGIC = b"\xfc\x01"
CQ_SIZE = 3
ANY_GAME = 255


def encode_compact_cq(game_id: int) -> bytes:
    """Three bytes: family marker, format version, requested game ID."""
    if type(game_id) is not int or not 1 <= game_id <= 255:
        raise ValueError("invalid compact CQ game ID")
    return CQ_MAGIC + bytes((game_id,))


def decode_compact_cq(data: bytes) -> int:
    """Fail closed on corrupt, unsupported or unrelated App payloads."""
    if type(data) is not bytes or len(data) != CQ_SIZE or data[:2] != CQ_MAGIC:
        raise ValueError("not a compact CQ v1")
    if not data[2]:
        raise ValueError("compact CQ game ID zero is reserved")
    return data[2]
