"""Ragtime App 1 Hands: version 2, App-specific CRC tag and channel.

Matches ragtime/core/src/protocol/Hands.cpp and docs/PROTOCOL.md.
"""
import hashlib
from .discovery import pack_call, unpack_call, decode_ragtime_hand, ragtime_hand_value

def _digest(call, round_id):
    if not 1 <= round_id <= 65535:
        raise ValueError("invalid App Hand round")
    return hashlib.sha256(call.upper().encode("ascii") +
                          bytes((2, 0, 1)) + round_id.to_bytes(2, "big")).digest()

def app_tag(call, round_id):
    return _digest(call, round_id)[4]

def app_channel(call, round_id, channels):
    if channels not in (8, 20, 40):
        raise ValueError("invalid App Hand channel count")
    return int.from_bytes(_digest(call, round_id)[:4], "big") % channels

def pack_app_hand(call, local_hand):
    value = ragtime_hand_value(local_hand)
    return (2 << 60) | (pack_call(call) << 32) | value

def unpack_app_hand(payload, known=()):
    if type(payload) is not int or not 0 <= payload < (1 << 63):
        raise ValueError("invalid 63-bit App Hand")
    if payload >> 60 != 2:
        raise ValueError("not an App Hand")
    call = unpack_call((payload >> 32) & 0x0FFFFFFF, known)
    if call.startswith("#"):
        raise ValueError("unresolved hashed App Hand sender")
    value = payload & 0xFFFFFFFF
    decode_ragtime_hand(value, call)
    return call, value
