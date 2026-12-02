"""Short, Ragtime-specific game envelopes for congested, narrow FSK links.

Ragtime's authenticated App header already carries source and destination,
so duplicating them inside every Radio Arcade v6 envelope burns airtime.
These are an *App 1 transport representation*, never a replacement for the
canonical, independently attributable packet saved in the session store.

FB 01 kind game session:u64 [sequence:u16 revision:u16 payload]
FB 02 START game session:u64 raw-initial-state (two-player directed only)
FB 02 SNAPSHOT game session:u64 seq:u16 rev:u16 state-len:u8 state trailer
FB 03 ACTION game session:u64 seq:u8 action (actor = source, rev = seq-1)
FB 03 COMMIT game session:u64 seq:u8 actor-side:u8 action (rev = seq)
FB 03 ACK game session:u64 seq:u8 acknowledged-kind:u8
FB 04 START game session:u64 initial-state-code:u8 [seed-details] (directed)
FB 04 START game session:u64 initial-state-code:u8 seed-len:u8 [seed] roster (hosted)

The version 1 basic controls (INVITE, ACCEPT, CANCEL_INVITE, JOIN_REQUEST)
omit sequence and revision, which must be zero. Other v1 kinds use the
extended header. Version 2 omits the two-player roster because the
coordinator and invitee are already in the outer Ragtime App record.

Version 6 full frames are still used on other transports, in legacy mode,
and when a frame cannot be represented without loss.
"""
from __future__ import annotations

import struct

from .wire import (Kind, Packet, decode_roster_state, decode_snapshot,
                   decode_action, encode_action, encode_roster_state, encode,
                   MAX_PACKET)

MAGIC = 0xFB
VERSION = 1
DUO_VERSION = 2
TURN_VERSION = 3
SEED_VERSION = 4  # deterministic starting states: 13-byte directed, compact roster hosted
BASIC = struct.Struct("!BBBBQ")
TURN = struct.Struct("!BBBBQB")
EXTENDED = struct.Struct("!BBBBQHH")
BASIC_KINDS = frozenset({
    Kind.INVITE, Kind.ACCEPT, Kind.CANCEL_INVITE, Kind.JOIN_REQUEST,
})
# Station ID must remain fully self-identifying. CQ uses its independent
# three-byte Hands format. Opaque frames retain their flags and full wrapper.
EXCLUDED_KINDS = frozenset({
    Kind.STATION_ID, Kind.ROLL_CALL, Kind.OPAQUE_STATE,
})

# Only games with known deterministic initial states are eligible. The sender
# independently regenerates the state and checks byte-for-byte equality;
# anything randomized, modified, or unknown silently uses v2 full START.
_SEEDED_SIMPLE = frozenset((1,2,3,6,8,11,12,13,14,15))
_POKER_OPTIONS = {
    1: ("draw",1), 2: ("draw",5), 3: ("draw",10), 4: ("draw",0),
    5: ("holdem",5), 6: ("holdem",10), 7: ("holdem",0),
    8: ("omaha",5), 9: ("omaha",10), 10: ("omaha",0),
}


def _seeded_state(game_id: int, players: tuple[str,...], sid: int, option: int, extra: bytes=b"") -> bytes:
    from .games.base import builtin_registry
    game = builtin_registry(load_plugins=False).by_id(game_id)
    if extra and option not in (12,13,14):
        raise ValueError("unexpected seeded START options")
    if game_id in _SEEDED_SIMPLE and option == 0:
        state=game.new_state(players)
    elif game_id==18 and option==11:
        state=game.new_seeded_state(players,sid)
    elif game_id==17 and option in (12,14) and len(extra)==4:
        state=game.initial_from_rng(players,int.from_bytes(extra,"big"),
                                    rules="classic" if option==14 else "quick")
    elif game_id==7 and option==13 and len(extra)==1:
        state=game.initial_from_map(players,extra[0])
    elif game_id==16 and option in _POKER_OPTIONS:
        variant,limit=_POKER_OPTIONS[option]
        if variant in ("holdem","omaha"):
            from .games import poker_holdem
            state=poker_holdem.initial(players,sid,limit,variant)
        else:
            state=game.new_session_deal(players,sid)
            if limit!=1:
                from .games import poker_tournament
                state=poker_tournament.initial(game,state,players,limit)
    else:
        raise ValueError("unsupported seeded starting state")
    return game.encode_state(state)


def _seed_option(game_id: int, state: bytes) -> tuple[int,bytes] | None:
    if game_id in _SEEDED_SIMPLE:return (0,b"")
    if game_id==18:return (11,b"")
    if game_id in (7,17):
        from .games.base import builtin_registry
        try:decoded=builtin_registry(load_plugins=False).by_id(game_id).decode_state(state)
        except ValueError:return None
        if game_id==7:return (13,bytes((decoded["map"],)))
        return (14 if decoded.get("version",1)>=3 else 12,
                decoded["card_seed"].to_bytes(4,"big") if decoded.get("version",1)>=3
                else decoded["rng"].to_bytes(4,"big"))
    if game_id!=16:return None
    from .games.table_games import PokerGame
    try: decoded=PokerGame().decode_state(state)
    except ValueError:return None
    option=(decoded.get("variant","draw"),decoded.get("limit",1))
    return next(((code,b"") for code,setting in _POKER_OPTIONS.items() if setting==option),None)


def _hosted_roster_suffix(players: tuple[str, ...]) -> bytes:
    """Compact fully attributable broadcast roster, host name supplied by Ragtime."""
    if not 2 <= len(players) <= 6:
        raise ValueError("hosted start must have two to six players")
    result=bytearray((len(players)-1,))
    for player in players[1:]:
        raw=player.encode("ascii")
        if not 1 <= len(raw) <= 15:
            raise ValueError("invalid hosted callsign")
        result.append(len(raw));result.extend(raw)
    return bytes(result)


def _parse_hosted_roster(data: bytes, sender: str) -> tuple[str,...]:
    from .service import station_name
    if not data or not 1 <= data[0] <= 5:
        raise ValueError("invalid hosted player count")
    pos=1
    players=[station_name(sender)]
    for _ in range(data[0]):
        if pos >= len(data) or not 1 <= data[pos] <= 15:
            raise ValueError("invalid hosted callsign length")
        size=data[pos];pos+=1
        if pos+size > len(data):
            raise ValueError("truncated hosted roster")
        try:name=station_name(data[pos:pos+size].decode("ascii"))
        except (ValueError,UnicodeError) as exc:raise ValueError("invalid hosted station") from exc
        players.append(name);pos+=size
    if pos!=len(data) or len(set(players))!=len(players):
        raise ValueError("invalid hosted roster trailing data or duplicates")
    return tuple(players)


def compact_game_packet(packet: Packet) -> bytes | None:
    """Pack only when decoding with Ragtime outer attribution is lossless."""
    if packet.flags or packet.kind in EXCLUDED_KINDS:
        return None
    if packet.kind in BASIC_KINDS:
        if packet.sequence or packet.revision or packet.payload:
            return None
        return BASIC.pack(MAGIC, VERSION, packet.kind, packet.game, packet.session)
    # Most interactive moves fit a single FSK data codeword once the
    # source, recipient and actor callsigns are supplied by Ragtime.
    # The full 64-bit session ID preserves collision safety even for
    # late observers. Longer games fall back to the original seq:u16.
    if (packet.destination != "*" and 1 <= packet.sequence <= 255
            and packet.kind in (Kind.ACTION, Kind.COMMIT, Kind.ACK)):
        turn = TURN.pack(MAGIC, TURN_VERSION, packet.kind, packet.game,
                         packet.session, packet.sequence)
        if packet.kind == Kind.ACK:
            if not packet.payload and packet.revision in (Kind.ACTION, Kind.COMMIT):
                return turn + bytes((packet.revision,))
        else:
            try:
                actor, action = decode_action(packet.payload)
            except ValueError:
                actor, action = "", b""
            if (packet.kind == Kind.ACTION and action and actor == packet.source
                    and packet.revision == packet.sequence - 1):
                return turn + action
            if (packet.kind == Kind.COMMIT and action
                    and packet.revision == packet.sequence
                    and actor in (packet.source, packet.destination)):
                return turn + bytes((0 if actor == packet.source else 1,)) + action
    if packet.kind == Kind.START and packet.sequence == packet.revision == 0:
        try:
            players, state = decode_roster_state(packet.payload)
            mode=_seed_option(packet.game,state)
            if mode is not None and players and players[0] == packet.source:
                code,extra=mode
                if _seeded_state(packet.game,players,packet.session,code,extra)==state:
                    header=BASIC.pack(MAGIC,SEED_VERSION,Kind.START,packet.game,packet.session)
                    if packet.destination == "*":
                        suffix=_hosted_roster_suffix(players)
                        return header + bytes((code,len(extra))) + extra + suffix
                    if players == (packet.source,packet.destination):
                        return header + bytes((code,)) + extra
        except (ValueError,KeyError,TypeError):
            pass  # Non-reproducible start remains the normal full-state START.
        if packet.destination != "*":
            try:
                players, state = decode_roster_state(packet.payload)
            except ValueError:
                return None
            if players == (packet.source, packet.destination):
                return BASIC.pack(MAGIC, DUO_VERSION, Kind.START, packet.game,
                                  packet.session) + state
    if packet.kind == Kind.SNAPSHOT and packet.destination != "*":
        try:
            players, state, last = decode_snapshot(packet.payload)
        except ValueError:
            return None
        if players == (packet.source, packet.destination):
            prefix = encode_roster_state(players, state)
            # Exact trailer, including FORFEIT_ACTION, is preserved.
            trailer = packet.payload[len(prefix):]
            if len(state) <= 255:
                return (EXTENDED.pack(MAGIC, DUO_VERSION, Kind.SNAPSHOT,
                                      packet.game, packet.session,
                                      packet.sequence, packet.revision)
                        + bytes((len(state),)) + state + trailer)
    # For all other types, just eliminate redundant source/dest callsigns.
    result = (EXTENDED.pack(MAGIC, VERSION, packet.kind, packet.game,
                            packet.session, packet.sequence, packet.revision)
              + packet.payload)
    if len(result) > MAX_PACKET:
        return None
    return result


def expand_game_packet(frame: bytes, *, sender: str, recipient: str) -> Packet:
    """Reconstruct v6 only from trusted, attributed outer Ragtime metadata."""
    if not isinstance(frame, bytes) or len(frame) < BASIC.size or frame[0] != MAGIC:
        raise ValueError("not a Ragtime short game frame")
    marker, version, kind_number, game_id, sid = BASIC.unpack_from(frame)
    if version not in (VERSION, DUO_VERSION, TURN_VERSION, SEED_VERSION) or not 1 <= game_id <= 255:
        raise ValueError("unsupported short game version or game ID")
    kind = Kind(kind_number)
    if not sender or not recipient or sender == recipient:
        raise ValueError("short game frame lacks distinct authenticated peers")
    if version == TURN_VERSION:
        if recipient == "*" or len(frame) < TURN.size or kind not in (
                Kind.ACTION, Kind.COMMIT, Kind.ACK):
            raise ValueError("short turn requires two directed players")
        seq = frame[TURN.size - 1]
        if seq == 0:
            raise ValueError("short turn requires a nonzero sequence")
        extra = frame[TURN.size:]
        if kind == Kind.ACK:
            if len(extra) != 1 or extra[0] not in (Kind.ACTION, Kind.COMMIT):
                raise ValueError("short ACK must identify the acknowledged move")
            packet = Packet(game_id, kind, sid, seq, extra[0], sender, recipient)
        elif kind == Kind.ACTION:
            if not extra or len(extra) > 200:
                raise ValueError("short ACTION requires a valid action payload")
            packet = Packet(game_id, kind, sid, seq, seq - 1,
                            sender, recipient, encode_action(sender, extra))
        else:
            if len(extra) < 2 or extra[0] not in (0, 1) or len(extra) - 1 > 200:
                raise ValueError("short COMMIT requires a valid actor and action")
            actor = sender if extra[0] == 0 else recipient
            packet = Packet(game_id, kind, sid, seq, seq,
                            sender, recipient, encode_action(actor, extra[1:]))
        encode(packet)
        return packet
    if version == VERSION and kind in BASIC_KINDS:
        if recipient == "*":
            raise ValueError("a directed game control must name a recipient")
        if len(frame) != BASIC.size:
            raise ValueError("short control has an invalid length")
        return Packet(game_id, kind, sid, 0, 0, sender, recipient)
    if version == SEED_VERSION:
        if kind != Kind.START or len(frame)<BASIC.size+1:
            raise ValueError("seeded start requires one valid option")
        option=frame[BASIC.size]
        if recipient=="*":
            if len(frame)<BASIC.size+3:
                raise ValueError("truncated hosted seeded START")
            seed_length=frame[BASIC.size+1]
            pos=BASIC.size+2
            if seed_length>4 or pos+seed_length>=len(frame):
                raise ValueError("invalid hosted seed length")
            extra=frame[pos:pos+seed_length]
            players=_parse_hosted_roster(frame[pos+seed_length:],sender)
        else:
            players=(sender,recipient)
            extra=frame[BASIC.size+1:]
        state=_seeded_state(game_id,players,sid,option,extra)
        packet=Packet(game_id,Kind.START,sid,0,0,sender,recipient,
                      encode_roster_state(players,state))
        encode(packet)
        return packet
    if version == DUO_VERSION and kind == Kind.START:
        if recipient == "*" or len(frame) <= BASIC.size:
            raise ValueError("two-player START requires a directed record and state")
        return Packet(game_id, kind, sid, 0, 0, sender, recipient,
                      encode_roster_state((sender, recipient), frame[BASIC.size:]))
    if len(frame) < EXTENDED.size:
        raise ValueError("truncated short game state header")
    _, _, _, _, _, sequence, revision = EXTENDED.unpack_from(frame)
    payload = frame[EXTENDED.size:]
    if version == DUO_VERSION and kind == Kind.SNAPSHOT:
        if recipient == "*" or not payload:
            raise ValueError("two-player snapshot requires a directed record")
        n = payload[0]
        if len(payload) < n + 2:
            raise ValueError("short snapshot state was truncated")
        state = payload[1:1 + n]
        tail = payload[1 + n:]
        if len(tail) != 1 + tail[0]:
            raise ValueError("short snapshot last-move length invalid")
        reconstructed = encode_roster_state((sender, recipient), state) + tail
        decode_snapshot(reconstructed)
        payload = reconstructed
    elif version != VERSION:
        raise ValueError("unsupported short game state format")
    packet = Packet(game_id, kind, sid, sequence, revision, sender, recipient,
                    payload)
    encode(packet)  # Revalidate game framing and payload size after expansion.
    return packet
