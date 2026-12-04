"""Ragtime v0 broadcast App record codec; no modem or Ragtime dependency.

Wire reference: baitisj/ragtime docs/PROTOCOL.md and core/src/protocol/Records.cpp.
Unsealed records do not consume item sequence numbers. The default sequence is 0
for a standalone sender that never sends sealed items.
"""
from __future__ import annotations

from dataclasses import dataclass
import time

FRAME_MARKER = 0xA0
APP_RECORD = 0x50
MAX_FRAME = 255
_ALPHABET = "\0ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/-"

@dataclass(frozen=True)
class AppRecord:
    app: int
    sender: str
    data: bytes
    seq: int = 0
    timestamp: int = 0
    to: str | None = None
    notice: str | None = None
    start: bool = False
    sealed: bool = False
    hands: tuple[int, int, int] | None = None  # round, delay tenths, channels

def pack_call(call):
    if not isinstance(call, str) or not 1 <= len(call) <= 10:
        raise ValueError("invalid Ragtime callsign length")
    if any(c not in _ALPHABET[1:] for c in call):
        raise ValueError("invalid Ragtime callsign character")
    codes = [_ALPHABET.index(c) for c in call] + [0]
    codes += [0] * (-len(codes) % 3)
    return b"".join(((a*40+b)*40+c).to_bytes(2, "big")
                    for a,b,c in zip(codes[::3],codes[1::3],codes[2::3]))

def _read_call(buf, at):
    chars = []
    while at + 2 <= len(buf):
        word = int.from_bytes(buf[at:at+2], "big")
        at += 2
        if word >= 64000:
            raise ValueError("invalid radix-40 word")
        codes = (word//1600, word//40%40, word%40)
        for i, code in enumerate(codes):
            if code == 0:
                if not chars or any(codes[i+1:]):
                    raise ValueError("invalid callsign terminator")
                return "".join(chars), at
            if code >= len(_ALPHABET) or len(chars) >= 10:
                raise ValueError("invalid callsign code")
            chars.append(_ALPHABET[code])
    raise ValueError("truncated callsign")

def _length(n):
    if not 0 <= n <= 16383:
        raise ValueError("record length out of range")
    return bytes([n]) if n < 128 else bytes([128 | (n & 127), n >> 7])

def encode_record(record):
    if not 1 <= record.app <= 65534 or not 0 <= record.seq <= 0xffffff or not 0 <= record.timestamp <= 0xffffffff:
        raise ValueError("invalid App record identity")
    flags = 0
    extra = b""
    if record.to is not None:
        flags |= 1
        extra += pack_call(record.to)
    if record.notice is not None:
        notice = record.notice.encode("utf-8")
        if len(notice) > 48:
            raise ValueError("notice exceeds 48 bytes")
        flags |= 2
        extra += bytes([len(notice)]) + notice
    if record.start:
        flags |= 4
    if record.sealed:
        flags |= 8
    if record.hands is not None:
        round_id, delay, channels = record.hands
        if record.sealed or not 1 <= round_id <= 65535 or not 1 <= delay <= 255 or not 1 <= channels <= 255:
            raise ValueError("invalid Hand window")
        flags |= 16
        extra += round_id.to_bytes(2,"big") + bytes([delay,channels])
    inner = (pack_call(record.sender) + record.seq.to_bytes(3,"big")
             + record.timestamp.to_bytes(4,"big") + record.app.to_bytes(2,"big")
             + bytes([flags]) + extra + bytes(record.data))
    return bytes([APP_RECORD]) + _length(len(inner)) + inner

def encode_frame(*records):
    frame = bytes([FRAME_MARKER]) + b"".join(encode_record(r) for r in records)
    if len(frame) > MAX_FRAME:
        raise ValueError("Ragtime broadcast frame exceeds 255 bytes")
    return frame

def wrap(data, *, app, sender, to=None, start=False, timestamp=None, seq=0, notice=None, hands=None):
    return encode_frame(AppRecord(app, sender, bytes(data), seq,
                                  int(time.time()) if timestamp is None else timestamp,
                                  to, notice, start, False, hands))

def payload_room(*, app, sender, to=None, notice=None, hands=None):
    # At the maximum length the LEB128 field is necessarily two bytes.
    return MAX_FRAME - len(wrap(b"", app=app, sender=sender, to=to,
                                notice=notice, hands=hands, timestamp=0)) - 1

def _decode_app(inner):
    sender, at = _read_call(inner, 0)
    if len(inner) - at < 10:
        raise ValueError("truncated App header")
    seq = int.from_bytes(inner[at:at+3],"big")
    timestamp = int.from_bytes(inner[at+3:at+7],"big")
    app = int.from_bytes(inner[at+7:at+9],"big")
    flags = inner[at+9]
    at += 10
    if not 1 <= app <= 65534:
        raise ValueError("invalid app ID")
    to = notice = hands = None
    if flags & 1:
        to, at = _read_call(inner, at)
    if flags & 2:
        if at >= len(inner):
            raise ValueError("missing notice length")
        size = inner[at]
        at += 1
        if size > 48 or at + size > len(inner):
            raise ValueError("invalid notice size")
        notice = inner[at:at+size].decode("utf-8", errors="replace")
        at += size
    if flags & 16:
        if flags & 8 or at + 4 > len(inner):
            raise ValueError("invalid Hand window")
        hands = (int.from_bytes(inner[at:at+2],"big"), inner[at+2], inner[at+3])
        if not all(hands):
            raise ValueError("invalid Hand window values")
        at += 4
    return AppRecord(app,sender,bytes(inner[at:]),seq,timestamp,to,notice,
                     bool(flags&4),bool(flags&8),hands)

def decode_frame(frame, *, app=None):
    """Return matching records; skip unrelated types and malformed App bodies.

    Reject a truncated/invalid outer frame atomically, never return partial results.
    Legacy recognition belongs to the caller's native packet validator.
    """
    if not frame or frame[0] != FRAME_MARKER or len(frame) > MAX_FRAME:
        raise ValueError("not a Ragtime v0 broadcast frame")
    at = 1
    records = []
    while at < len(frame):
        kind = frame[at]
        at += 1
        if kind == 0 or at >= len(frame):
            raise ValueError("invalid record header")
        size = frame[at]
        at += 1
        if size & 128:
            if at >= len(frame) or frame[at] & 128:
                raise ValueError("invalid LEB128 length")
            size = (size & 127) | (frame[at] << 7)
            at += 1
        end = at + size
        if end > len(frame):
            raise ValueError("truncated record")
        if kind == APP_RECORD:
            try:
                record = _decode_app(frame[at:end])
            except ValueError:
                pass
            else:
                if app is None or record.app == app:
                    records.append(record)
        at = end
    return records
