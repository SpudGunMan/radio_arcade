"""Standalone App 1 wire adapter, shared with the existing plugin formats."""
from .ragtime_framing import decode_frame, wrap, payload_room, FRAME_MARKER
from .ragtime_integration import fragment, Reassembler
from .ragtime_short import compact_game_packet, expand_game_packet, MAGIC
from .wire import decode, encode, Packet, Kind

class ArcadeFraming:
    def __init__(self, callsign):
        self.callsign = callsign
        self.reassembly = Reassembler()

    def tx(self, raw):
        packet = decode(raw)
        if not isinstance(packet, Packet) or packet.source != self.callsign:
            raise ValueError("Ragtime TX requires a locally attributed full Arcade packet")
        if packet.kind == Kind.ROLL_CALL:
            raise ValueError("Ragtime Hands need coordinated Data2G window handling")
        to = None if packet.destination == "*" else packet.destination
        room = payload_room(app=1, sender=self.callsign, to=to)
        compact = compact_game_packet(packet)
        candidate = compact if compact is not None and len(compact) <= room else raw
        return [wrap(part, app=1, sender=self.callsign, to=to,
                     start=(packet.kind == Kind.INVITE and i == 0))
                for i, part in enumerate(fragment(candidate, room))]

    def rx(self, raw):
        # Native game IDs can equal the frame marker. Validate native framing
        # first, rather than mistaking game ID 160 for a Ragtime frame.
        try:
            decode(raw)
        except ValueError:
            pass
        else:
            return [raw]
        if not raw or raw[0] != FRAME_MARKER:
            return []
        try:
            records = decode_frame(raw, app=1)
        except ValueError:
            return []
        result = []
        for record in records:
            # Do not advertise Hands support until tags/windows are integrated.
            if record.hands or not record.data:
                continue
            try:
                part = self.reassembly.receive(record.sender, record.data)
                if part is None:
                    continue
                if part[0] == MAGIC:
                    part = encode(expand_game_packet(part, sender=record.sender,
                                                    recipient=record.to or "*"))
                packet = decode(part)
                if (not isinstance(packet, Packet) or packet.source != record.sender
                        or (record.to and packet.destination != record.to)):
                    continue
                result.append(part)
            except (ValueError, KeyError, IndexError):
                continue
        return result
