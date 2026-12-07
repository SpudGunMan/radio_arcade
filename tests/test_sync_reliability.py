"""Regression tests for poor-condition sync reliability improvements."""
from types import SimpleNamespace
from unittest.mock import Mock

from radio_arcade.connected import ConnectedConnection
from radio_arcade.ragtime_integration import RagtimeTransport, Reassembler, fragment
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind, Packet, decode, encode, encode_action, encode_snapshot


class MemRadio:
    supports_compact = True

    def __init__(self, fail_send: bool = False):
        self.sent: list[bytes] = []
        self.fail_send = fail_send

    def send(self, frame: bytes) -> None:
        if self.fail_send:
            raise OSError("link down")
        self.sent.append(frame)

    def close(self) -> None:
        pass


def _make_pair(tmp_path, *, compact: bool = True):
    host_radio, guest_radio = MemRadio(), MemRadio()
    host = ArcadeService("N0AAA", host_radio, SessionStore(tmp_path / "host.db"), compact_turns=compact)
    guest = ArcadeService("N0BBB", guest_radio, SessionStore(tmp_path / "guest.db"), compact_turns=compact)
    host._stop.set()
    host._worker.join(2)
    guest._stop.set()
    guest._worker.join(2)
    return host, guest, host_radio, guest_radio


def _pump(a, ra, b, rb):
    while ra.sent or rb.sent:
        while ra.sent:
            b.receive_frame(ra.sent.pop(0))
        while rb.sent:
            a.receive_frame(rb.sent.pop(0))


def test_state_conflict_snapshot_repairs_when_sync_requested(tmp_path):
    host, guest, hr, gr = _make_pair(tmp_path)
    try:
        sid = host.create_game("tic-tac-toe", "N0BBB")
        _pump(host, hr, guest, gr)
        guest.accept_invite(sid)
        _pump(host, hr, guest, gr)

        host.legal_action(sid, b"\x00")
        _pump(host, hr, guest, gr)

        # Simulate guest diverging at revision 1 and receiving a conflicting commit.
        game = host.registry.by_id(1)
        wrong_state = game.encode_state(
            game.apply_action(game.new_state(("N0AAA", "N0BBB")), ("N0AAA", "N0BBB"), "N0AAA", b"\x01")
        )
        guest._sessions[sid]["state"] = wrong_state
        guest._sessions[sid]["last_action"] = b"\x01"
        gr.sent.clear()

        # Re-delivering commit(1) detects State conflict and requests sync.
        commit1 = encode(Packet(1, Kind.COMMIT, int(sid, 16), 1, 1, "N0AAA", "N0BBB", encode_action("N0AAA", b"\x00")))
        guest.receive_frame(commit1)
        assert "State conflict" in guest.session(sid)["error"]
        assert any(decode(f).kind == Kind.SYNC_REQUEST for f in gr.sent)

        _pump(host, hr, guest, gr)
        assert guest.session(sid)["error"] == ""
        assert guest.session(sid)["view"]["cells"][0] == "X"
        assert guest.session(sid)["view"]["cells"][1] == " "
    finally:
        host.close()
        guest.close()


def test_hosted_guest_missed_start_recovers_on_commit(tmp_path):
    host, guest, hr, gr = _make_pair(tmp_path, compact=False)
    try:
        sid = host.create_game("tic-tac-toe", hosted=True)
        _pump(host, hr, guest, gr)
        guest.join_game(sid)
        _pump(host, hr, guest, gr)

        host.start_game(sid)
        hr.sent.clear()  # Drop hosted START!

        host.legal_action(sid, b"\x04")  # Coordinator plays center -> broadcasts COMMIT(1)
        _pump(host, hr, guest, gr)

        assert guest.session(sid)["status"] == "active"
        assert guest.session(sid)["revision"] == 1
        assert guest.session(sid)["view"]["cells"][4] == "X"
    finally:
        host.close()
        guest.close()


def test_out_of_order_commits_are_buffered_and_applied(tmp_path):
    host, guest, hr, gr = _make_pair(tmp_path, compact=False)
    try:
        sid = host.create_game("tic-tac-toe", "N0BBB")
        _pump(host, hr, guest, gr)
        guest.accept_invite(sid)
        _pump(host, hr, guest, gr)

        # Deliver COMMIT(2) before COMMIT(1) directly.
        p1 = encode_action("N0AAA", b"\x00")
        p2 = encode_action("N0BBB", b"\x04")
        c2 = encode(Packet(1, Kind.COMMIT, int(sid, 16), 2, 2, "N0AAA", "N0BBB", p2))
        c1 = encode(Packet(1, Kind.COMMIT, int(sid, 16), 1, 1, "N0AAA", "N0BBB", p1))

        guest.receive_frame(c2)
        assert guest.session(sid)["revision"] == 0
        guest.receive_frame(c1)
        assert guest.session(sid)["revision"] == 2
        assert guest.session(sid)["view"]["cells"][0] == "X"
        assert guest.session(sid)["view"]["cells"][4] == "O"
    finally:
        host.close()
        guest.close()


def test_implicit_acks_and_no_extra_ack_on_sync_request(tmp_path):
    host, guest, hr, gr = _make_pair(tmp_path, compact=False)
    try:
        sid = host.create_game("tic-tac-toe", "N0BBB")
        _pump(host, hr, guest, gr)
        guest.accept_invite(sid)
        # Guest still has ACCEPT in outbox until START arrives.
        assert guest.store.has_outgoing(sid, "N0AAA", int(Kind.ACCEPT), 0)
        # Deliver ACCEPT to host, drop ACK(ACCEPT), deliver START to guest.
        host.receive_frame(gr.sent.pop(0))
        start_frames = [f for f in hr.sent if decode(f).kind == Kind.START]
        assert start_frames
        hr.sent.clear()
        guest.receive_frame(start_frames[0])
        assert not guest.store.has_outgoing(sid, "N0AAA", int(Kind.ACCEPT), 0)

        # Guest requests sync: host should send SNAPSHOT without an extra ACK.
        gr.sent.clear()
        guest.request_sync(sid)
        assert guest.store.has_outgoing(sid, "N0AAA", int(Kind.SYNC_REQUEST), 0)
        sync_frame = gr.sent.pop(0)
        host.receive_frame(sync_frame)
        kinds = [decode(f).kind for f in hr.sent]
        assert Kind.SNAPSHOT in kinds
        assert Kind.ACK not in kinds

        # Receiving SNAPSHOT retires SYNC_REQUEST.
        guest.receive_frame(hr.sent.pop(0))
        assert not guest.store.has_outgoing(sid, "N0AAA", int(Kind.SYNC_REQUEST), 0)
    finally:
        host.close()
        guest.close()


def test_failed_local_send_does_not_burn_retry_budget(tmp_path):
    radio = MemRadio()
    svc = ArcadeService("N0AAA", radio, SessionStore(tmp_path / "svc.db"))
    svc._stop.set()
    svc._worker.join(2)
    try:
        sid = svc.create_game("tic-tac-toe", "N0BBB")
        svc.store.db.execute("UPDATE outbox SET next_at=0 WHERE session=?", (sid,))
        svc.store.db.commit()
        radio.fail_send = True
        svc._retry_game_packets()
        row = svc.store.db.execute("SELECT attempts FROM outbox WHERE session=?", (sid,)).fetchone()
        assert row["attempts"] == 1
        assert not svc.store.failed_outgoing(session=sid)
    finally:
        svc.close()


def test_reassembler_survives_slow_fragment_gaps():
    now = [0.0]
    reasm = Reassembler(clock=lambda: now[0])
    payload = b"X" * 100
    parts = fragment(payload, 50)
    assert len(parts) >= 3
    assert reasm.receive("N0AAA", parts[0]) is None
    now[0] = 250.0
    assert reasm.receive("N0AAA", parts[1]) is None
    now[0] = 500.0
    for part in parts[2:-1]:
        assert reasm.receive("N0AAA", part) is None
    assert reasm.receive("N0AAA", parts[-1]) == payload


def test_connected_buffer_gates_retries_and_reconnect_skips_clean_finished(tmp_path):
    conn = object.__new__(ConnectedConnection)
    conn.connected = SimpleNamespace(is_set=lambda: True)
    conn._tx_buffer_bytes = 512
    assert not conn.app_retries_ready()
    conn._tx_buffer_bytes = 0
    assert conn.app_retries_ready()

    host, guest, hr, gr = _make_pair(tmp_path)
    try:
        sid = host.create_game("tic-tac-toe", "N0BBB")
        _pump(host, hr, guest, gr)
        guest.accept_invite(sid)
        _pump(host, hr, guest, gr)
        host._sessions[sid]["status"] = "finished"
        host._save(host._sessions[sid])
        hr.sent.clear()
        host._transport_status("connected", "N0BBB")
        assert hr.sent == []
    finally:
        host.close()
        guest.close()


def test_sea_warfare_guest_move_does_not_mutate_private_fleet_before_commit(tmp_path):
    host, guest, hr, gr = _make_pair(tmp_path, compact=False)
    try:
        sid = host.create_game("sea-warfare", "N0BBB")
        _pump(host, hr, guest, gr)
        guest.accept_invite(sid)
        _pump(host, hr, guest, gr)

        fleet_a = [[0, 1, 2, 3, 4], [20, 21, 22, 23], [30, 31, 32], [40, 41, 42], [50, 51, 52], [60, 61]]
        fleet_b = [[0, 1, 2, 3, 4], [20, 21, 22, 23], [30, 31, 32], [40, 41, 42], [50, 51, 52], [60, 61]]
        host.place_battleship_fleet(sid, fleet_a)
        _pump(host, hr, guest, gr)
        guest.place_battleship_fleet(sid, fleet_b)
        _pump(host, hr, guest, gr)

        # Host moves ship 0 down to pass turn to guest.
        host.legal_action(sid, bytes((201,)))
        _pump(host, hr, guest, gr)
        assert guest.session(sid)["current_player"] == "N0BBB"

        # Guest moves ship 0 down (packed=1 -> action=201).
        guest.legal_action(sid, bytes((201,)))
        before_commit = guest.store.load_private_game_data(sid)["ships"][0]
        assert before_commit == [0, 1, 2, 3, 4]

        # Deliver to host and get COMMIT back -> now private fleet updates.
        _pump(host, hr, guest, gr)
        after_commit = guest.store.load_private_game_data(sid)["ships"][0]
        assert after_commit == [10, 11, 12, 13, 14]
    finally:
        host.close()
        guest.close()
