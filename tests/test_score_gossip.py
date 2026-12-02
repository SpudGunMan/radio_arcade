"""Air-gapped score postcard codec, persistence, and complete-game reporting."""
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from radio_arcade.score_gossip import arcade_awards, encode_gossip, decode_gossip
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind
from scripts.simulate_game_turn_airtime import SimulatedAir


class ScoreGossipTests(unittest.TestCase):
    def test_codec_4_own_and_3_forwarded_fit_one_low_rate_word(self):
        own=encode_gossip("AG7SU","AG7SU",[(1,12345),(3,12344),(17,999),(18,800)])
        forwarded=encode_gossip("N0AAA","AG7SU",[(1,5432),(3,12344),(9,100)])
        self.assertEqual(len(own),19)
        self.assertEqual(len(forwarded),20)
        self.assertEqual(decode_gossip(own,"AG7SU"),("AG7SU",[(1,12345),(3,12344),(17,999),(18,800)]))
        self.assertEqual(decode_gossip(forwarded,"AG7SU"),("N0AAA",[(1,5432),(3,12344),(9,100)]))
        for bad in (own[:-1],own+b"\x00",bytes([2])+own[1:],b"\x01\x00\x01\x01\x00\x00\x00",b"\x01\x00\x02\x01\x00\x00\x01\x01\x00\x00\x02"):
            with self.subTest(bad=bad.hex()),self.assertRaises(ValueError):
                decode_gossip(bad,"AG7SU")
        with self.assertRaises(ValueError):
            encode_gossip("AG7SU","AG7SU",[(1,3),(1,6)])
        with self.assertRaises(ValueError):
            encode_gossip("AG7SU","AG7SU",[(1,1<<24)])

    def test_persistent_merge_does_not_double_count_finished_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"scores.sqlite3"
            store=SessionStore(path)
            try:
                awards={"AG7SU":1000,"N0AAA":100}
                self.assertEqual(store.record_arcade_result("DEADBEEF",1,awards),2)
                self.assertEqual(store.record_arcade_result("DEADBEEF",1,awards),0)
                self.assertEqual(store.record_arcade_result("FEEDFACE",1,awards),2)
                self.assertEqual(store.arcade_top_for("AG7SU"),[(1,2000)])
                self.assertEqual(store.hear_arcade_scores("AG7SU",[(1,600)]),0)
                self.assertEqual(store.hear_arcade_scores("N0BBB",[(3,12344)]),1)
                self.assertEqual(store.hear_arcade_scores("N0BBB",[(3,12000)]),0)
                self.assertEqual(store.arcade_top_for("N0BBB"),[(3,12344)])
            finally:store.close()
            again=SessionStore(path)
            try:self.assertEqual(again.arcade_top_for("AG7SU"),[(1,2000)])
            finally:again.close()

    def test_complete_game_scores_and_relay_only_when_requested(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"RADIO_ARCADE_HOME":tmp}):
            air=SimulatedAir()
            nodes=[ArcadeService(call,air.station(),SessionStore(Path(tmp)/f"{call}.db"))
                   for call in ("AG7SU","N0AAA","N0BBB")]
            host,guest,neighbor=nodes
            neighbor_score_events=[]
            neighbor.subscribe(lambda event: neighbor_score_events.append(event.name) if event.name=="arcade_scores_updated" else None)
            try:
                sid=host.create_game("tic-tac-toe",peer="N0AAA")
                air.pump();guest.accept_invite(sid);air.pump()
                if host.session(sid)["status"]=="lobby":host.start_game(sid);air.pump()
                for actor,move in ((host,0),(guest,3),(host,1),(guest,4),(host,2)):
                    actor.legal_action(sid,bytes([move]));air.pump()
                self.assertEqual(host.session(sid)["status"],"finished")
                best=host.store.arcade_top_for("AG7SU")
                loser=guest.store.arcade_top_for("N0AAA")
                self.assertEqual(len(best),1)
                self.assertEqual(best[0][0],1)
                self.assertTrue(500<best[0][1]<=1000)
                self.assertEqual(host.store.arcade_top_for("N0AAA"),loser)
                self.assertTrue(0<loser[0][1]<best[0][1])
                self.assertEqual(host.store.arcade_leaderboard()[0]["scoring_version"],2)
                self.assertEqual(neighbor.store.arcade_leaderboard()[0]["source"],"witnessed")
                self.assertIn("arcade_scores_updated",neighbor_score_events)
                late=ArcadeService("N0LATE",air.station(),SessionStore(Path(tmp)/"late.db"))
                try:
                    late_events=[]
                    late.subscribe(lambda event: late_events.append(event.name) if event.name=="arcade_scores_updated" else None)
                    air.sent.clear()
                    self.assertTrue(host.send_score_gossip())
                    air.pump()
                    self.assertEqual(late.store.arcade_top_for("AG7SU"),best)
                    self.assertEqual(late.store.arcade_leaderboard()[0]["scoring_version"],2)
                    self.assertEqual(late.store.arcade_leaderboard()[0]["source"],"gossip")
                    self.assertIn("arcade_scores_updated",late_events)
                finally:late.close()
                self.assertEqual(len(air.sent),1)
                self.assertEqual(air.sent[0][0].kind,Kind.SCORE_GOSSIP)
                self.assertEqual(neighbor.store.arcade_top_for("AG7SU"),best)
                self.assertEqual(neighbor.store.arcade_leaderboard()[0]["source"],"witnessed")
                air.sent.clear()
                observer=ArcadeService("N0OBS",air.station(),SessionStore(Path(tmp)/"obs.db"),observer_mode=True)
                try:self.assertFalse(observer.send_score_gossip())
                finally:observer.close()
            finally:
                for node in nodes:node.close()

    def test_idle_turn_countdown_cancellation_and_resumption(self):
        with tempfile.TemporaryDirectory() as tmp:
            air=SimulatedAir()
            host=ArcadeService("AG7SU",air.station(),SessionStore(Path(tmp)/"one.db"))
            peer=ArcadeService("N0AAA",air.station(),SessionStore(Path(tmp)/"peer.db"))
            try:
                host.store.record_arcade_result("X",1,{"AG7SU":1000})
                sid=host.create_game("tic-tac-toe",peer="N0AAA")
                air.pump();peer.accept_invite(sid);air.pump()
                if host.session(sid)["status"]=="lobby":host.start_game(sid);air.pump()
                marker=host._gossip_turn()
                self.assertEqual(marker,(sid,0))
                host._gossip_turn_marker=marker
                host._gossip_turn_since-=host.GOSSIP_TURN_IDLE_S+10
                host._last_tx_activity-=host.GOSSIP_TRAFFIC_QUIET_S+10
                host._last_rx_activity-=host.GOSSIP_TRAFFIC_QUIET_S+10
                self.assertFalse(host.store.has_arcade_outgoing())
                air.sent.clear()
                host._maybe_gossip()
                self.assertEqual(host.score_gossip_status()["status"],"countdown")
                self.assertEqual(air.sent,[])  # countdown is not an RF burst
                self.assertTrue(host.cancel_score_gossip())
                self.assertEqual(host.score_gossip_status()["status"],"idle")
                host._maybe_gossip()
                self.assertEqual(air.sent,[])  # cancel suppresses this revision
                # A newly started local turn may propose again.
                host._gossip_suppressed.clear()
                host._maybe_gossip()
                self.assertEqual(host.score_gossip_status()["status"],"countdown")
                host._gossip_countdown["at"]-=host.GOSSIP_COUNTDOWN_S+1
                host._maybe_gossip()
                self.assertEqual([f[0].kind for f in air.sent],[Kind.SCORE_GOSSIP])
                self.assertFalse(host.cancel_score_gossip())
            finally:host.close();peer.close()

    def test_gossip_cancels_when_move_is_committed_or_other_traffic_heard(self):
        with tempfile.TemporaryDirectory() as tmp:
            air=SimulatedAir()
            host=ArcadeService("AG7SU",air.station(),SessionStore(Path(tmp)/"one.db"))
            peer=ArcadeService("N0AAA",air.station(),SessionStore(Path(tmp)/"peer.db"))
            try:
                host.store.record_arcade_result("X",1,{"AG7SU":1000})
                sid=host.create_game("tic-tac-toe",peer="N0AAA")
                air.pump();peer.accept_invite(sid);air.pump()
                if host.session(sid)["status"]=="lobby":host.start_game(sid);air.pump()
                marker=host._gossip_turn()
                host._gossip_turn_marker=marker
                host._gossip_turn_since-=host.GOSSIP_TURN_IDLE_S+10
                host._last_tx_activity-=host.GOSSIP_TRAFFIC_QUIET_S+10
                host._last_rx_activity-=host.GOSSIP_TRAFFIC_QUIET_S+10
                host._maybe_gossip()
                self.assertEqual(host.score_gossip_status()["status"],"countdown")
                host.legal_action(sid,b"\x00");air.pump()
                host._maybe_gossip()
                self.assertEqual(host.score_gossip_status()["status"],"idle")
                self.assertNotIn(Kind.SCORE_GOSSIP,[frame[0].kind for frame in air.sent])
            finally:host.close();peer.close()

    def test_finished_historical_game_backfills_once_on_startup(self):
        from radio_arcade.practice import PracticeService
        from radio_arcade.store import default_data_dir
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"RADIO_ARCADE_HOME":tmp}):
            one=PracticeService("AG7SU")
            sid=one.create_game("tic-tac-toe")
            one.forfeit_game(sid)
            self.assertEqual(one.session(sid)["status"],"finished")
            one.close()
            path=default_data_dir()/"practice.sqlite3"
            db=SessionStore(path)
            with db._lock,db.db:
                db.db.execute("DELETE FROM arcade_high_scores")
                db.db.execute("DELETE FROM arcade_score_results")
            db.close()
            again=PracticeService("AG7SU")
            try:
                self.assertEqual(again.store.arcade_top_for("AG7SU"),[(1,25)])
                self.assertEqual(again.store.arcade_leaderboard()[0]["scoring_version"],2)
                self.assertEqual(again.store.record_arcade_result(sid,1,{"AG7SU":100}),0)
            finally:again.close()

    def test_web_score_endpoint_is_read_only(self):
        from radio_arcade.practice import PracticeService
        from radio_arcade.web import WebController
        from radio_arcade.settings import Settings
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{"RADIO_ARCADE_HOME":tmp}):
            settings=Settings(callsign="AG7SU",transport="practice")
            web=WebController(settings,service_factory=lambda _:PracticeService("AG7SU"),
                              settings_path=str(Path(tmp)/"settings.json"))
            try:
                web.engine.store.record_arcade_result("MOCK-DONE",1,{"AG7SU":1000})
                status,result=web.dispatch("GET","/api/leaderboard",b"")
                self.assertEqual(status,200)
                self.assertEqual(result["scores"][0]["score"],1000)
                self.assertEqual(result["scores"][0]["player"],"AG7SU")
                status,result=web.dispatch("GET","/api/state",b"")
                self.assertEqual(status,200)
                self.assertEqual(result["leaderboard"][0]["game_id"],1)
                status,result=web.dispatch("POST","/api/leaderboard/gossip",b"{}")
                self.assertNotEqual(status,200)  # practice never keys radio
            finally:web.close()

    def test_scoring_is_game_agnostic_and_forfeit_aware(self):
        base={"status":"finished","players":["AG7SU","N0AAA"],"view":{"winner":"AG7SU"}}
        self.assertEqual(arcade_awards(base),{"AG7SU":1000,"N0AAA":100})
        self.assertEqual(arcade_awards({**base,"view":{"winner":None}}),{"AG7SU":400,"N0AAA":400})
        self.assertEqual(arcade_awards({**base,"forfeited_by":"AG7SU","view":{"winner":None}}),{"AG7SU":100,"N0AAA":1000})

if __name__=="__main__":unittest.main()
