"""Ragtime-native Radio Arcade UI, exercised against Ragtime's real RPC fake."""

import tempfile
import unittest

from radio_arcade.ragtime_tabs import (ARCADE, HEX_BOARD_TOP, HEX_GUIDE_Y, _arcade_fit,
                                       _native_wrapped_blocks, _native_chat_rows,
                                       grid_action, grid_geometry, hex_geometry)
from radio_arcade.game_guides import guide_for
from radio_arcade.ragtime_integration import RagtimeArcade, fragment, MAX_FRAME
from radio_arcade.wire import Packet, Kind, encode, encode_compact

try:
    from ragtime_plugin import Plugin, FakeRagtime, pair, pump
except ImportError:
    Plugin = None


class NativeTextWrappingTests(unittest.TestCase):
    def test_all_builtin_guides_preserve_every_word_and_fit_native_label(self):
        for key in ("uno", "poker", "wayfarer", "world-conquest", "open-word-tiles",
                    "battleship-classic", "sea-warfare", "signal-siege", "scorched-earth"):
            for i, instruction in enumerate(guide_for(key), 1):
                with self.subTest(game=key, instruction=i):
                    blocks=_native_wrapped_blocks(instruction, first_indent=f"{i}. ",rest_indent="   ")
                    self.assertGreater(len(blocks),0)
                    self.assertTrue(all(len(block.encode("utf-8"))<=180 for block in blocks))
                    self.assertTrue(all(len(line)<=29 for block in blocks for line in block.splitlines()))
                    # Joining blocks must not silently clip any instruction.
                    text=" ".join(" ".join(block.splitlines()) for block in blocks)
                    self.assertEqual(" ".join(text.split())[len(f"{i}. "):], instruction)

    def test_long_chat_stays_legible_and_preserves_every_word(self):
        message="The last transmission was delayed, but the game state is synchronized and your next turn is ready."
        rows=_native_chat_rows([{"sender":"AG7SU","body":message}])
        self.assertGreater(len(rows),1)
        self.assertTrue(all(len(row["label"])<=29 for row in rows))
        self.assertEqual(" ".join(row["label"] for row in rows),"AG7SU: "+message)
        self.assertEqual(len({row["id"] for row in rows}),len(rows))
        self.assertTrue(all(len(row["label"].encode("utf-8"))<=400 for row in rows))


class GeometryTests(unittest.TestCase):
    def test_grid_bounds_and_occupied_squares(self):
        g = grid_geometry(640, 480, 3, 3)
        self.assertIsNotNone(g)
        x, y, size, _, _ = g
        board = {"cells": [" "] * 9}
        self.assertEqual(
            grid_action("tic-tac-toe", board, g, x + size / 2, y + size / 2), b"\x00"
        )
        self.assertEqual(
            grid_action("tic-tac-toe", board, g, x + 2.5 * size, y + 2.5 * size),
            b"\x08",
        )
        board["cells"][0] = "X"
        self.assertIsNone(
            grid_action("tic-tac-toe", board, g, x + size / 2, y + size / 2)
        )
        self.assertIsNone(grid_action("tic-tac-toe", board, g, x - 1, y))
        self.assertIsNone(grid_action("tic-tac-toe", board, g, x + 3 * size, y))
        self.assertIsNone(grid_action("nim", board, g, x + size / 2, y + size / 2))

    def test_connect_four_column_and_full_column(self):
        g = grid_geometry(600, 570, 7, 6)
        x, y, size, _, _ = g
        board = {"cells": [" "] * 42}
        self.assertEqual(
            grid_action("connect-four", board, g, x + 3.5 * size, y + size), b"\x03"
        )
        board["cells"][3] = "X"
        self.assertIsNone(
            grid_action("connect-four", board, g, x + 3.5 * size, y + size)
        )
        self.assertIsNone(grid_action("connect-four", {"cells": []}, g, x, y))
        self.assertIsNone(grid_geometry(100, 100, 7, 6))


@unittest.skipUnless(Plugin is not None, "Ragtime's Python SDK is required")
class NativeTabTests(unittest.TestCase):
    def setUp(self):
        if not hasattr(Plugin, "open_tab"):
            self.skipTest("SDK predates native plugin tabs")
        self.temp_a = tempfile.TemporaryDirectory()
        self.temp_b = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_a.cleanup)
        self.addCleanup(self.temp_b.cleanup)
        self.a = FakeRagtime(call="AG7SU", app=1)
        self.b = FakeRagtime(call="K7ABC", app=1)
        self.pa = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.pb = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.aa = RagtimeArcade(self.pa, data_dir=self.temp_a.name, enable_web=False)
        self.ab = RagtimeArcade(self.pb, data_dir=self.temp_b.name, enable_web=False)
        self.a.attach(self.pa)
        self.b.attach(self.pb)
        pair(self.a, self.b)
        pump(self.a, self.b)
        self.addCleanup(self.stop)

    def stop(self):
        self.pa.stop()
        self.pb.stop()
        pump(self.a, self.b)

    def test_watch_live_opens_selected_stream_without_rf(self):
        from unittest.mock import patch
        class Follower:
            selected='Club'
            def current(self):return {'active':False,'stream_url':'https://example.org/watch'}
            def close(self):pass
        self.ab.tabs._live_follower=Follower()
        self.ab.tabs.show_live_games()
        pump(self.a,self.b)
        baseline=len(self.b.sent)
        with patch('webbrowser.open',return_value=True) as opened:
            self.ab.tabs._live_control('live-watch')
            opened.assert_called_once_with('https://example.org/watch')
        self.assertEqual(len(self.b.sent),baseline)

    def test_saved_feed_sources_gui_switches_hosts_without_airtime(self):
        self.ab.tabs.show_live_games()
        pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs._live_control('live-feeds')
        pump(self.a,self.b)
        self.assertIn('Show source',str(self.b.asks[0]))
        self.b.answer_ask({'source':'@add'})
        pump(self.a,self.b)
        self.assertIn('Save Arcade Live feed',str(self.b.asks[0]))
        self.b.answer_ask({'name':'Club One','url':'https://club.example.com',
                           'header':'X-Arcade-Feed-Key','secret':'local-secret'})
        pump(self.a,self.b)
        manager=self.ab.tabs._live_follower
        self.assertEqual(manager.selected,'Club One')
        self.assertEqual(manager.profiles['Club One']['header_value'],'local-secret')
        self.assertNotIn('local-secret',str(self.ab.tabs._live_layout()))
        self.assertEqual(len(self.b.sent),before)
        self.ab.tabs._live_control('live-feeds')
        pump(self.a,self.b)
        self.b.answer_ask({'source':'@add'})
        pump(self.a,self.b)
        self.b.answer_ask({'name':'Club Two','url':'https://other.example.com',
                           'header':'','secret':''})
        pump(self.a,self.b)
        self.assertEqual(manager.selected,'Club Two')
        self.ab.tabs._live_control('live-feeds')
        pump(self.a,self.b)
        self.b.answer_ask({'source':'Club One'})
        pump(self.a,self.b)
        self.assertEqual(manager.selected,'Club One')
        self.ab.tabs._live_control('live-feeds')
        pump(self.a,self.b)
        self.b.answer_ask({'source':'@manual'})
        pump(self.a,self.b)
        self.assertEqual(manager.selected,'')
        self.assertEqual(len(self.b.sent),before)
        # Entering a code from any operator is independent of selected feed.
        self.ab.tabs.control('arcade:live','live-code','1ABC','done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['code']=='1ABC'
        assert len(self.b.sent)==before
        self.ab.tabs._forget('arcade:live')
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        self.assertIn('Club One',self.ab.tabs._live_follower.profiles)
        self.assertEqual(self.ab.tabs._live_follower.selected,'')

    def test_manual_code_dialog_survives_live_refresh_and_cancel(self):
        from radio_arcade.live_games import LiveGames
        tabs=self.ab.tabs
        tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        tabs.control('arcade:live','live-submit',None,'');pump(self.a,self.b)
        tabs.changed();pump(self.a,self.b)
        self.b.answer_ask({'code':'1abc'});pump(self.a,self.b)
        assert tabs._live_player['code']=='1ABC'
        tabs.control('arcade:live','live-submit',None,'');pump(self.a,self.b)
        self.b.answer_ask(None);pump(self.a,self.b)
        assert tabs._live_player['code']=='1ABC'
        host=LiveGames(':memory:');host.start(1,game='trivia')
        try:
            code=host.snapshot()['round']['extended_code']
            tabs.control('arcade:live','live-submit',None,'');pump(self.a,self.b)
            tabs.changed();pump(self.a,self.b)
            self.b.answer_ask({'code':code});pump(self.a,self.b)
            assert tabs._live_player['code']==code
            assert tabs._live_player['challenge']['prompt']==host.snapshot()['round']['question']
            assert len(self.b.sent)==before
        finally:host.close()

    def test_live_code_click_and_inherited_locator_need_no_enter(self):
        tabs=self.ab.tabs
        tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.b.set_station(locator='CN85pm')
        pump(self.a,self.b)
        tabs.control('arcade:live','live-code','6abc','change')
        tabs.control('arcade:live','live-load-code',None,'')
        pump(self.a,self.b)
        assert tabs._live_player['grid']=='CN85'
        assert len(self.b.sent)==before
        tabs.control('arcade:live','live-grid','FN31','change')
        pump(self.a,self.b)
        assert tabs._live_can_send()
        tabs.control('arcade:live','live-transmit',None,'')
        pump(self.a,self.b)
        assert len(self.b.sent)==before+1 and not self.b.asks

    def test_dx_checkin_prompts_grid_and_never_transmits_until_confirmation(self):
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs.control('arcade:live','live-code','6ABC','done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['game']=='dx_checkin'
        self.ab.tabs.control('arcade:live','live-grid','CN85','done')
        pump(self.a,self.b)
        assert len(self.b.sent)==before
        self.ab.tabs.control('arcade:live','live-transmit',None,'')
        pump(self.a,self.b)
        assert len(self.b.sent)==before+1

    def test_live_host_preset_selector_and_custom_overrides_without_rf(self):
        self.aa.tabs.show_live_games()
        pump(self.a,self.b)
        baseline=len(self.a.sent)
        self.aa.tabs._live_control('live-start')
        pump(self.a,self.b)
        self.assertIn('Host Arcade Live',str(self.a.asks[0]))
        self.a.answer_ask({'mode':'party','game':'geography','preset':'global',
            'minutes':'','vote_minutes':'','reveal_seconds':'','duration':'',
            'bands':'20m,40m'})
        pump(self.a,self.b)
        snap=self.aa.engine.live_games.snapshot()
        self.assertEqual(snap['timing'],{'preset':'global','round_minutes':1440,
                                        'vote_minutes':20,'reveal_seconds':90})
        self.assertEqual(snap['bands'],['20m','40m'])
        self.assertEqual(snap['round']['game_key'],'geography')
        self.assertEqual(len(self.a.sent),baseline)
        self.aa.engine.live_games.end()
        self.aa.tabs._live_control('live-start')
        pump(self.a,self.b)
        self.a.answer_ask({'mode':'fixed','game':'trivia','preset':'local',
            'minutes':'7','vote_minutes':'2','reveal_seconds':'40',
            'duration':'60','bands':'40m'})
        pump(self.a,self.b)
        custom=self.aa.engine.live_games.snapshot()
        self.assertEqual(custom['timing'],{'preset':'local','round_minutes':7,
                                          'vote_minutes':2,'reveal_seconds':40})
        self.assertAlmostEqual(custom['ends_at']-self.aa.engine.live_games.clock(),3600,delta=5)
        self.assertEqual(len(self.a.sent),baseline)

    def test_globus_live_geography_map_click_selects_without_automatic_rf(self):
        from radio_arcade.live_geography import map_points
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        baseline=len(self.b.sent)
        self.ab.tabs.control('arcade:live','live-code','5ABC','done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['game']=='geography'
        assert [x['letter'] for x in map_points('5ABC')]==list('ABCD')
        # Native Arcade canvas A-D buttons are local; clicking is not RF.
        self.ab.tabs._live_control('live-choice','C','pick')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['choice']=='C'
        assert len(self.b.sent)==baseline
        self.ab.tabs._live_control('live-transmit')
        pump(self.a,self.b)
        assert len(self.b.sent)==baseline+1

    def test_extended_code_populates_ragtime_question_and_confirms_rf(self):
        from radio_arcade.live_games import LiveGames
        host=LiveGames(':memory:');host.start(1,game='trivia')
        ext=host.snapshot()['round']['extended_code']
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs.control('arcade:live','live-code',ext,'done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['challenge']['prompt']==host.snapshot()['round']['question']
        assert len(self.b.sent)==before and not self.b.asks
        self.ab.tabs.control('arcade:live','live-choice','A','pick')
        assert len(self.b.sent)==before
        self.ab.tabs.control('arcade:live','live-transmit',None,'')
        pump(self.a,self.b)
        assert len(self.b.sent)==before+1
        host.close()

    def test_extended_geography_clue_still_opens_globus_without_auto_tx(self):
        from radio_arcade.live_games import LiveGames
        host=LiveGames(':memory:');host.start(1,game='geography')
        r=host.snapshot()['round']
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs.control('arcade:live','live-code',r['extended_code'],'done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['challenge']['prompt']==r['question']
        assert len(self.b.sent)==before and not self.b.asks
        self.ab.tabs.control('arcade:live','live-choice','A','pick')
        assert len(self.b.sent)==before
        host.close()

    def test_public_show_follow_join_never_transmits_until_confirmed(self):
        class FakeFollower:
            def current(self):return dict(schema='radio-arcade.live-cue.v1',active=True,
                round_code='3ABC',extended_code='3ABC-400F',
                game='game_vote',title='Vote for the next game',
                prompt='Vote for next minigame',options=['Trivia','Minority','Geography','DX'])
            def close(self):pass
        self.ab.tabs._live_follower=FakeFollower()
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs._live_control('live-join');pump(self.a,self.b)
        assert self.ab.tabs._live_player['code']=='3ABC-400F'
        assert not self.b.asks and len(self.b.sent)==before
        self.ab.tabs._live_control('live-choice','B','pick')
        assert len(self.b.sent)==before
        self.ab.tabs._live_control('live-transmit')
        pump(self.a,self.b)
        assert len(self.b.sent)==before+1

    def test_typed_four_digit_game_code_opens_vote_prompt_without_tx(self):
        self.ab.tabs.show_live_games();pump(self.a,self.b)
        before=len(self.b.sent)
        self.ab.tabs.control('arcade:live','live-code','3ABC','done')
        pump(self.a,self.b)
        assert self.ab.tabs._live_player['code']=='3ABC'
        assert not self.b.asks and len(self.b.sent)==before
        self.ab.tabs.control('arcade:live','live-choice','A','pick')
        pump(self.a,self.b)
        assert not self.b.asks and len(self.b.sent)==before
        self.ab.tabs.control('arcade:live','live-transmit',None,'')
        pump(self.a,self.b)
        assert len(self.b.sent)==before+1

    def test_live_vote_canvas_counts_and_countdown(self):
        from radio_arcade.live_games import submission
        live = self.aa.engine.live_games
        now = [1000.]
        live.clock = lambda: now[0]
        live.start(1,mode="party",vote_minutes=1,reveal_seconds=2)
        self.aa.tabs.show_live_games()
        pump(self.a,self.b)
        # Canvas uses wall time for the presentation clock; label is stable.
        ops = self.a.paint("arcade:live",width=700,height=600)
        self.assertTrue(any("ANSWERS CLOSE" in op for op in ops))
        live.reveal()
        now[0]+=2
        live.tick()
        self.aa.tabs.changed()
        pump(self.a,self.b)
        live.receive(submission("K7ABC",live.snapshot()["round"]["code"],"B"))
        self.aa.tabs.changed()
        pump(self.a,self.b)
        ops=self.a.paint("arcade:live",width=700,height=600)
        words=" ".join(str(op[3]) for op in ops if op[0]=="text")
        self.assertIn("VOTE CLOSES",words)
        self.assertIn("1 votes",words)
        self.assertIn("LEADING",words)

    def _invite(self, game="tic-tac-toe", *, poker_hands="1"):
        self.a.control("arcade", "actions", "new")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.lobby_view, "games")
        self.assertEqual(self.a.asks, [])
        self.a.control("arcade", "game-picker", game, "change")
        pump(self.a, self.b)
        self.a.control("arcade", "invite-game")
        pump(self.a, self.b)
        self.assertEqual(len(self.a.asks), 1)
        values={"peer":"K7ABC"}
        if game=="poker":
            values.update(poker_variant="draw",poker_hands=poker_hands)
        self.a.answer_ask(values)
        pump(self.a, self.b)
        sid = self.ab.engine.sessions()[0]["id"]
        self.assertIn("game:" + sid, self.a.tabs)
        self.assertIn("arcade", self.b.tabs)
        return sid

    def _canvas_click(self, fake, tabs, tab, action, *, width=700, height=560):
        fake.paint(tab, width=width, height=height)
        button = next(a for a in tabs.action_hitboxes.get(tab, ()) if a["id"] == action)
        x, y, w, h = button["rect"]
        fake.pointer(tab, "down", x + w / 2, y + h / 2)
        fake.pointer(tab, "up", x + w / 2, y + h / 2)
        pump(self.a, self.b)

    def _wayfarer_click(self, tab, action):
        self.a.paint(tab, width=700, height=560)
        rect=next(r for r in self.aa.tabs.hitboxes[tab]["rects"] if r[4]==action)
        x,y,w,h,_=rect
        self.a.pointer(tab,"down",x+w/2,y+h/2)
        self.a.pointer(tab,"up",x+w/2,y+h/2)
        pump(self.a,self.b)

    def _accept(self, sid):
        self.b.control("arcade", "sessions", sid, "open")
        pump(self.a, self.b)
        self.assertIn("game:" + sid, self.b.tabs)
        self._canvas_click(self.b, self.ab.tabs, "game:" + sid, "accept")
        if self.aa.engine.session(sid)["status"] == "lobby":
            self._canvas_click(self.a, self.aa.tabs, "game:" + sid, "start")
        self.assertEqual(self.aa.engine.session(sid)["status"], "active")
        self.assertEqual(self.ab.engine.session(sid)["status"], "active")

    def test_world_score_reporting_is_opt_in_and_never_radio(self):
        self.a.control('arcade','actions','scores')
        pump(self.a,self.b)
        control=self.a.find_control('arcade','world-score-share')
        self.assertIn('DX Cluster',control['label'])
        sent=(len(self.a.sent),len(self.b.sent))
        self.a.control('arcade','world-score-share')
        pump(self.a,self.b)
        self.assertEqual(len(self.a.asks),1)
        self.assertIn('DX Cluster',str(self.a.asks[0]))
        self.assertEqual((len(self.a.sent),len(self.b.sent)),sent)
        self.a.answer_ask(None)  # cancel: never silently submit a report
        pump(self.a,self.b)
        self.assertEqual((len(self.a.sent),len(self.b.sent)),sent)

    def test_solo_scoreboard_shows_personal_and_heard_callsigns_and_target(self):
        self.aa.engine.store.record_arcade_result('LOCAL-SOLO-1',19,{'AG7SU':650},
            performance={'AG7SU':{'score':650,'result':'solo','solo':True}})
        self.aa.engine.store.hear_arcade_scores('N0AAA',[(19,850)],version=2)
        before=(len(self.a.sent),len(self.b.sent))
        self.a.control('arcade','actions','scores')
        pump(self.a,self.b)
        labels=' '.join(str(item.get('label','')) for item in self.a.tabs['arcade']['side']
                        if isinstance(item,dict))
        for fragment in ('SOLO CHALLENGES','AG7SU','N0AAA','650','850','201'):
            self.assertIn(fragment,labels)
        operations=self.a.paint('arcade',width=760,height=650)
        canvas=' '.join(str(op[3]) for op in operations if op[0]=='text')
        for fragment in ('AG7SU','N0AAA','650','850'):
            self.assertIn(fragment,canvas)
        self.a.control('arcade','geo-launch')
        pump(self.a,self.b)
        geo_labels=' '.join(str(item.get('label','')) for item in
                            self.a.tabs['arcade:geo']['side'] if isinstance(item,dict))
        self.assertIn('AG7SU',geo_labels)
        self.assertIn('N0AAA',geo_labels)
        self.assertIn('201',geo_labels)
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)

    def test_globus_geography_is_in_normal_game_library_and_new_game_picker(self):
        from radio_arcade.ragtime_tabs import GEO_LIBRARY_KEY
        before=(len(self.a.sent), len(self.b.sent))
        self.assertFalse(self.aa.engine.sessions())
        catalog=self.aa.tabs._library_catalog()
        self.assertEqual(catalog[0].key,GEO_LIBRARY_KEY)
        self.assertEqual(catalog[0].min_players,1)
        self.assertNotIn(GEO_LIBRARY_KEY,{g.key for g in self.aa.tabs._catalog()})
        # The solo option is never advertised for RF CQ/invitations.
        self.assertNotIn("game:"+GEO_LIBRARY_KEY,
                         [item["id"] for item in next(i for i in self.a.menu
                           if i["id"]=="invite")["items"]])
        self.a.paint("arcade",width=900,height=620)
        first=self.aa.tabs.home_hitboxes["arcade"][0]
        self.assertEqual(first[4],GEO_LIBRARY_KEY)
        self.a.pointer("arcade","down",first[0]+first[2]/2,first[1]+first[3]/2)
        pump(self.a,self.b)
        self.assertIn("arcade:geo",self.a.tabs)
        self.assertEqual(self.a.asks,[])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        self.assertFalse(self.aa.engine.sessions())
        self.a.control("arcade:geo","geo-home")
        pump(self.a,self.b)

        self.a.control("arcade","actions","new")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.lobby_view,"games")
        picker=self.a.find_control("arcade","game-picker")
        table=self.a.find_control("arcade","games")
        self.assertIn(GEO_LIBRARY_KEY,[option["value"] for option in picker["options"]])
        geo_row=next(row for row in table["rows"] if row["id"]==GEO_LIBRARY_KEY)
        self.assertIn("Solo",str(geo_row))
        self.a.control("arcade","game-picker",GEO_LIBRARY_KEY,"change")
        pump(self.a,self.b)
        self.assertEqual(self.a.find_control("arcade","game-picker")["value"],GEO_LIBRARY_KEY)
        action=self.a.find_control("arcade","invite-game")
        self.assertIn("Play solo",action["label"])
        self.a.control("arcade","invite-game")
        pump(self.a,self.b)
        self.assertIn("arcade:geo",self.a.tabs)
        self.assertEqual(self.a.asks,[])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        self.assertFalse(self.aa.engine.sessions())
        self.a.control("arcade:geo","geo-home")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.lobby_view,"games")
        self.a.control("arcade","lobby-view","games")
        pump(self.a,self.b)
        self.a.control("arcade","games",GEO_LIBRARY_KEY,"open")
        pump(self.a,self.b)
        self.assertIn("arcade:geo",self.a.tabs)
        self.assertEqual(self.a.asks,[])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)

    def test_globus_geography_solo_from_scores_records_best_without_rf(self):
        from radio_arcade.geo_challenge import GAME_ID
        layers = self.a.globus_layers  # True SDK 1.8+ layers, not monkeypatches.
        before=(len(self.a.sent),len(self.b.sent))
        self.a.control("arcade","actions","scores")
        pump(self.a,self.b)
        self.assertIsNotNone(self.a.find_control("arcade","geo-launch"))
        self.a.control("arcade","geo-launch")
        pump(self.a,self.b)
        tab="arcade:geo"
        self.assertIn(tab,self.a.tabs)
        self.a.control(tab,"geo-mode","dxcc","change")
        self.a.control(tab,"geo-start")
        pump(self.a,self.b)
        game=self.aa.geo_challenge.game
        self.assertEqual(game.mode,"dxcc")
        self.assertEqual(game.phase,"question")
        self.assertIn("arcade-geo-guess",layers)
        self.assertTrue(self.pa.has_globus)
        for q in game.questions:
            self.assertTrue(self.a.globus_click(q.lat,q.lon))
            pump(self.a,self.b)
            self.assertEqual(game.phase,"feedback")
            self.assertEqual(len(layers["arcade-geo-guess"]["marks"]),3)
            self.a.control(tab,"geo-next")
            pump(self.a,self.b)
        self.assertEqual(game.phase,"finished")
        self.assertEqual(game.total,1000)
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        best=next(item for item in self.aa.engine.arcade_leaderboard()
                  if item["game_id"]==GAME_ID)
        self.assertEqual(best["score"],1000)
        self.assertEqual(best["player"],"AG7SU")
        self.assertFalse(layers)
        self.assertEqual(self.a.errors,[])
        self.a.control(tab,"geo-home")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.lobby_view,"scores")
        self.a.paint("arcade",width=900,height=580)
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)

    def test_world_dice_roll_visible_in_native_overview_and_move_history(self):
        from radio_arcade.games.world_geo import TERRITORIES
        sid=self._invite("world-conquest")
        self._accept(sid)
        game=self.aa.engine.registry.by_id(17)
        state=game.decode_state(self.aa.engine.session(sid)["state"])
        a=next(i for i in range(42) if state["owner"][i]==0 and
               any(state["owner"][j]!=0 for j in TERRITORIES[i].adjacent))
        d=next(j for j in TERRITORIES[a].adjacent if state["owner"][j]!=0)
        self.aa.engine.legal_action(sid,bytes((0x10,a)))
        pump(self.a,self.b)
        self.aa.engine.legal_action(sid,bytes((0x21,a,d,3,0)))
        pump(self.a,self.b)
        tab="game:"+sid
        for station,plugin in ((self.a,self.aa),(self.b,self.ab)):
            self.assertIsNotNone(plugin.engine.session(sid).get("last_dice"))
            side=station.tabs[tab]["side"]
            contents=" ".join(str(item.get("label","")) for item in side if isinstance(item,dict))
            self.assertIn('LAST CONFIRMED DICE',contents)
            self.assertIn('Attacker',contents)
            self.assertIn('Defender',contents)
            self.assertIn('R2',contents)
            station.control(tab,"panel","moves","change")
            pump(self.a,self.b)
            move_side=station.tabs[tab]["side"]
            move_text=" ".join(str(item.get("label","")) for item in move_side if isinstance(item,dict))
            self.assertIn('CONFIRMED DICE HISTORY',move_text)
        self.assertEqual(self.aa.engine.session(sid)['last_dice'],
                         self.ab.engine.session(sid)['last_dice'])

    def test_world_conquest_globus_button_is_optional_and_reuses_native_moves(self):
        from radio_arcade.world_globus import REGIONS_LAYER, ARMIES_LAYER
        sid=self._invite("world-conquest")
        self._accept(sid)
        tab="game:"+sid
        button=self.a.find_control(tab,"globus")
        self.assertIsNotNone(button)
        self.assertTrue(button.get("enabled",True))
        self.assertTrue(self.pa.has_globus)
        before=(len(self.a.sent),len(self.b.sent))
        self.assertIsNone(self.aa.world_globus.session_id)
        self.a.control(tab,"globus")
        pump(self.a,self.b)
        self.assertEqual(self.aa.world_globus.session_id,sid)
        layers=self.a.globus_layers  # Real SDK 1.8 RPC validation.
        self.assertIn(REGIONS_LAYER,layers)
        self.assertIn(ARMIES_LAYER,layers)
        self.assertEqual(self.a.errors,[])
        self.assertIn("Back to map",self.a.find_control(tab,"globus")["label"])
        self.a.paint(tab,width=700,height=600)
        self.assertEqual(self.aa.tabs.hitboxes[tab]["polygons"],[])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        # Actual GlobusClick.mark tuple selects through existing game UI.
        row=self.aa.engine.session(sid)
        view=row["view"]
        i=next(r["id"] for r in view["regions"] if r["owner"]==view["turn_seat"])
        loc=view["regions"][i]
        self.assertTrue(self.a.globus_click(loc["lat"],loc["lon"],
                         mark=(REGIONS_LAYER,f"wc:r:{i}:0")))
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.world_plan[tab]["selected"],i)
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        # Native commands still work with Globus enabled. Only Commit sends
        # the game action; both stations advance their canonical revision.
        def world_command(command):
            self.a.paint(tab,width=700,height=600)
            rect=next(r for r in self.aa.tabs.hitboxes[tab]["controls"] if r[4]==command)
            x,y,w,h,_=rect
            self.a.pointer(tab,"down",x+w/2,y+h/2)
            self.a.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)
        world_command("add-rest")
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        world_command("commit")
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        self.assertEqual(self.ab.engine.session(sid)["revision"],1)
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"attack")
        self.assertIn(ARMIES_LAYER,layers)
        self.assertNotEqual((len(self.a.sent),len(self.b.sent)),before)
        self.a.control(tab,"more","globus")
        pump(self.a,self.b)
        self.assertIsNone(self.aa.world_globus.session_id)
        self.assertFalse(layers)
        self.a.paint(tab,width=700,height=600)
        self.assertTrue(self.aa.tabs.hitboxes[tab]["polygons"])
        self.assertEqual(self.a.errors,[])
        self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"world-conquest")
        # Unmodified canvas remains accessible after opting out.
        self.a.paint(tab,width=700,height=600)
        self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"world-conquest")

    def test_dots_board_draws_only_dots_and_lines_and_sends_single_edge(self):
        sid=self._invite("dots-and-boxes")
        self._accept(sid)
        tab="game:"+sid
        for width,height in ((360,355),(760,600)):
            with self.subTest(width=width,height=height):
                ops=self.a.paint(tab,width=width,height=height)
                self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"table-game")
                self.assertEqual(len(self.aa.tabs.hitboxes[tab]["rects"]),24)
                # One line per legal edge, a dot at each vertex; no button-like
                # background blocks or owner numbers in the 3x3 box interiors.
                circles=[op for op in ops if op[0]=="ellipse"]
                self.assertEqual(len(circles),16)
                lines=[op for op in ops if op[0]=="lines"]
                self.assertGreaterEqual(len(lines),24)
                self.assertIsNotNone(self.a.find_control(tab,"dots-edge"))
                self.assertIsNotNone(self.a.find_control(tab,"dots-draw"))
        rect=self.aa.tabs.hitboxes[tab]["rects"][0]
        x,y,w,h,action=rect
        self.assertEqual(action,[0])
        self.a.pointer(tab,"down",x+w/2,y+h/2)
        self.a.pointer(tab,"up",x+w/2,y+h/2)
        pump(self.a,self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        self.assertEqual(self.ab.engine.session(sid)["revision"],1)
        self.assertEqual(self.aa.tabs.hitboxes.get(tab,{}).get("kind"),"table-game")
        # Guest takes the next turn via the native keyboard-accessible chooser.
        self.b.control(tab,"dots-edge",1,"change")
        self.b.control(tab,"dots-draw",None,"click")
        pump(self.a,self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"],2)
        self.assertEqual(self.ab.engine.session(sid)["revision"],2)

    def test_world_conquest_commands_stay_onscreen_at_small_sizes(self):
        sid=self._invite("world-conquest")
        self._accept(sid)
        tab="game:"+sid
        for width,height in ((320,295),(360,360),(460,440),(760,600)):
            with self.subTest(width=width,height=height):
                ops=self.a.paint(tab,width=width,height=height)
                texts=[op[3] for op in ops if op[0]=="text"]
                self.assertTrue(any("COMMIT" in text for text in texts))
                self.assertTrue(any("ALL LEFT" in text for text in texts))
                self.assertTrue(any(("NEXT OWNED" if height<425 or width<420 else "CLEAR")
                                    in text for text in texts))
                self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"world-conquest")
                self.assertFalse(self.a.errors)
                # All command rectangles, including the ones requiring a
                # selection, are placed inside the viewport by the layout.
                command_rects=[
                    op for op in ops if op[0]=="rect" and
                    145<=op[2]<=235 and op[1]>=15
                ]
                self.assertTrue(command_rects)
                for op in command_rects:
                    self.assertLessEqual(op[2]+op[4],height+1)
                if width>=460 and height>=440:
                    self.assertGreater(len(self.aa.tabs.hitboxes[tab]["polygons"]),42)
                    self.assertTrue(any(op[0]=="polygon" for op in ops))
        # Phase transitions cannot push critical controls below the map.
        fresh=self.aa.engine.session(sid)
        territory=next(r for r in fresh["view"]["regions"]
                       if r["owner"]==fresh["view"]["turn_seat"])
        self.aa.engine.legal_action(sid,bytes((0x10,territory["id"])))
        pump(self.a,self.b)
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"attack")
        for phase,marker in (("attack","END ATTACKS"),("fortify","END TURN")):
            self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],phase)
            for width,height in ((320,295),(430,380),(760,600)):
                ops=self.a.paint(tab,width=width,height=height)
                self.assertTrue(any(marker in op[3] for op in ops if op[0]=="text"))
                self.assertTrue(all(0<=y and y+h<=height for x,y,w,h,_ in
                                    self.aa.tabs.hitboxes[tab]["controls"]))
                self.assertFalse(self.a.errors)
            if phase=="attack":
                self.aa.engine.legal_action(sid,bytes((0x30,)))
                pump(self.a,self.b)

    def test_world_conquest_clicking_selected_polygon_unselects(self):
        sid=self._invite("world-conquest")
        self._accept(sid)
        tab="game:"+sid
        width,height=760,640
        self.a.paint(tab,width=width,height=height)
        view=self.aa.engine.session(sid)["view"]
        region=view["regions"][11]  # Brazil is a large, clickable land polygon.
        controls=5
        rows=(controls+2)//3
        map_top=131+max(48,rows*39+34)+25
        scale=min((width-28)/900,(height-map_top-43)/355)
        x0=(width-900*scale)/2
        x=x0+(region["lon"]+180)*2.5*scale
        y=map_top+(86-region["lat"])*2.4*scale
        self.a.pointer(tab,"down",x,y)
        self.a.pointer(tab,"up",x,y)
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.world_plan[tab]["selected"],11)
        self.a.paint(tab,width=width,height=height)
        self.a.pointer(tab,"down",x,y)
        self.a.pointer(tab,"up",x,y)
        pump(self.a,self.b)
        self.assertIsNone(self.aa.tabs.world_plan[tab]["selected"])
        self.assertEqual(self.aa.engine.session(sid)["revision"],0)
        self.assertEqual(self.ab.engine.session(sid)["revision"],0)
        self.assertEqual(self.a.errors,[])

    def test_world_conquest_incremental_commit_and_single_roll_on_tiny_tab(self):
        sid=self._invite("world-conquest")
        self._accept(sid)
        tab="game:"+sid
        def click(command):
            self.a.paint(tab,width=320,height=295)
            rect=next((r for r in self.aa.tabs.hitboxes[tab]["controls"] if r[4]==command),None)
            self.assertIsNotNone(rect,command)
            x,y,w,h,_=rect
            self.assertLessEqual(y+h,295)
            self.a.pointer(tab,"down",x+w/2,y+h/2)
            self.a.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)
            self.assertEqual(self.aa.engine.session(sid)["state"],self.ab.engine.session(sid)["state"])
        original=self.aa.engine.session(sid)["view"]["remaining"]
        self.assertGreater(original,1)
        click("next-owned")
        click("add-one")
        self.assertEqual(self.aa.engine.session(sid)["revision"],0)
        click("commit")
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        self.assertEqual(self.aa.engine.session(sid)["view"]["remaining"],original-1)
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"reinforce")
        click("next-owned")
        click("add-rest")
        click("commit")
        self.assertEqual(self.aa.engine.session(sid)["revision"],2)
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"attack")
        click("next-source")
        row=self.aa.engine.session(sid)
        for _ in range(42):
            source=self.aa.tabs.world_plan[tab]["source"]
            if source is not None and any(
                    row["view"]["regions"][i]["owner"]!=row["view"]["turn_seat"]
                    for i in row["view"]["regions"][source]["neighbors"]):
                break
            click("next-source")
        click("next-target")
        before=self.aa.engine.session(sid)["revision"]
        click("attack")
        self.assertEqual(self.aa.engine.session(sid)["revision"],before+1)
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"attack")
        self.assertFalse(self.a.errors)

    def test_world_conquest_tiny_tab_can_play_without_visible_map(self):
        sid=self._invite("world-conquest")
        self._accept(sid)
        tab="game:"+sid
        def click(command):
            self.a.paint(tab,width=320,height=295)
            hit=self.aa.tabs.hitboxes[tab]
            rect=next((entry for entry in hit["controls"] if entry[4]==command),None)
            self.assertIsNotNone(rect,(command,hit["controls"]))
            x,y,w,h,_=rect
            self.assertLess(y+h,295)
            self.a.pointer(tab,"down",x+w/2,y+h/2)
            self.a.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)

        self.a.paint(tab,width=320,height=295)
        self.assertFalse(self.aa.tabs.hitboxes[tab]["polygons"])
        click("next-owned")
        selected=self.aa.tabs.world_plan[tab]["selected"]
        self.assertIsNotNone(selected)
        self.assertEqual(self.aa.engine.session(sid)["revision"],0)
        click("add-rest")
        click("commit")
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"attack")
        self.assertEqual(self.ab.engine.session(sid)["revision"],1)

        # Cycling selects a valid attacker/adjacent enemy even if the
        # mini-map is too small to click.
        click("next-source")
        row=self.aa.engine.session(sid)
        view=row["view"]
        for _ in range(42):
            source=self.aa.tabs.world_plan[tab]["source"]
            if source is not None and any(
                view["regions"][i]["owner"]!=view["turn_seat"]
                for i in view["regions"][source]["neighbors"]):
                break
            click("next-source")
        self.assertIsNotNone(source)
        click("next-target")
        target=self.aa.tabs.world_plan[tab]["target"]
        self.assertIn(target,view["regions"][source]["neighbors"])
        self.assertNotEqual(view["regions"][source]["owner"],view["regions"][target]["owner"])
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        # Advance rather than resolve a possibly long attack in this test.
        click("attack-end")
        self.assertEqual(self.aa.engine.session(sid)["view"]["phase"],"fortify")
        self.assertEqual(self.ab.engine.session(sid)["revision"],2)
        click("next-source")
        self.assertIsNotNone(self.aa.tabs.world_plan[tab]["source"])
        click("turn-end")
        self.assertEqual(self.aa.engine.session(sid)["revision"],3)
        self.assertEqual(self.ab.engine.session(sid)["revision"],3)
        self.assertFalse(self.a.errors)

    def test_uno_native_responsive_cards_and_controls_do_not_overlap(self):
        """Compact and normal Ragtime canvas layouts are not shrunk 560px mocks."""
        sid=self._invite("uno")
        self._accept(sid)
        tab="game:"+sid
        for station,arcade in ((self.a,self.aa),(self.b,self.ab)):
            for width,height in ((280,300),(310,340),(360,360),(390,420),
                                 (650,560),(720,720)):
                with self.subTest(station=station.call,width=width,height=height):
                    ops=station.paint(tab,width=width,height=height)
                    actions=arcade.tabs.hitboxes[tab]["rects"]
                    # Every clickable card, page control, color picker and
                    # draw button is actually inside the real canvas.
                    for x,y,w,h,action in actions:
                        self.assertGreaterEqual(x,0,(width,height,action))
                        self.assertGreaterEqual(y,0,(width,height,action))
                        self.assertLessEqual(x+w,width+.01,(width,height,action))
                        self.assertLessEqual(y+h,height+.01,(width,height,action))
                    # No invisible draw action under a playable card; users
                    # must be able to click the intended control reliably.
                    draw=next((r for r in actions if r[4]==("draw",255)),None)
                    card_actions=[r for r in actions if r[4][0] in ("play","wild")]
                    if draw is not None:
                        for card in card_actions:
                            self.assertTrue(card[1]+card[3]<=draw[1],
                                            (width,height,card,draw))
                    faces=[op for op in ops if op[0]=="text"]
                    strings=[item[3] for item in faces]
                    self.assertTrue(any("COLOR CLASH" in t for t in strings))
                    self.assertTrue(any("HAND" in t for t in strings))
                    self.assertTrue(any("DRAW PILE" in t for t in strings))
                    self.assertTrue(any("ACTIVE COLOR" in t for t in strings))
                    # Other players have a count and no actual card faces.
                    self.assertTrue(any("cards" in t or "UNO!" in t for t in strings))
        self.assertEqual(self.aa.engine.session(sid)["state"],
                         self.ab.engine.session(sid)["state"])

    def test_uno_native_hidden_hand_page_draw_and_two_station_sync(self):
        sid=self._invite("uno");self._accept(sid)
        tab="game:"+sid
        row=self.aa.engine.session(sid)
        self.assertEqual(row["game_id"],15)
        self.assertEqual(row["view"]["uno"]["hands"][0]["count"],7)
        self.assertEqual(row["view"]["uno"]["hands"][1]["count"],7)
        def click(fake, arcade, action, *, width=360,height=360):
            fake.paint(tab,width=width,height=height)
            rect=next(r for r in arcade.tabs.hitboxes[tab]["rects"] if r[4]==action)
            x,y,w,h,_=rect
            self.assertTrue(0<=x<x+w<=width and 0<=y<y+h<=height)
            fake.pointer(tab,"down",x+w/2,y+h/2)
            fake.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)
            self.assertEqual(self.aa.engine.session(sid)["state"],
                             self.ab.engine.session(sid)["state"])
        ops=self.a.paint(tab,width=360,height=360)
        self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"uno")
        text=[op[3] for op in ops if op[0]=="text"]
        self.assertTrue(any("YOUR HAND" in entry for entry in text))
        self.assertTrue(any("▧" in entry for entry in text))
        self.assertEqual(len(row["state"]),64)
        # Seven local cards are paged on the small canvas, without TX.
        self.assertIn(("next",0),[r[4] for r in self.aa.tabs.hitboxes[tab]["rects"]])
        before=self.aa.engine.session(sid)["revision"]
        click(self.a,self.aa,("next",0))
        self.assertEqual(self.aa.engine.session(sid)["revision"],before)
        self.assertEqual(self.aa.tabs.uno_pages[tab],1)
        click(self.a,self.aa,("draw",255))
        self.assertEqual(self.aa.engine.session(sid)["revision"],before+1)
        self.assertEqual(self.ab.engine.session(sid)["current_player"],"K7ABC")
        guest_ops=self.b.paint(tab,width=360,height=360)
        self.assertTrue(any("YOUR HAND" in op[3] for op in guest_ops if op[0]=="text"))

    def test_holdem_omaha_native_public_board_and_private_hole_cards(self):
        for variant, count in (("holdem",2),("omaha",4)):
            with self.subTest(variant=variant):
                self.aa.tabs._created({"game":"poker","peer":"K7ABC",
                                      "poker_variant":variant,"poker_hands":"5"})
                pump(self.a,self.b)
                sid=self.ab.engine.sessions()[0]["id"]
                self._accept(sid)
                tab="game:"+sid
                row=self.aa.engine.session(sid)
                self.assertEqual(row["view"]["poker"]["variant"],variant)
                self.assertEqual(len(row["state"]),77)
                self.assertEqual(row["view"]["poker"]["board_count"],0)
                def click(fake,arcade,action):
                    fake.paint(tab,width=360,height=360)
                    r=next(rect for rect in arcade.tabs.hitboxes[tab]["rects"] if rect[4]==action)
                    x,y,w,h,_=r
                    self.assertTrue(0<=x<x+w<=360 and 0<=y<y+h<=360)
                    fake.pointer(tab,"down",x+w/2,y+h/2)
                    fake.pointer(tab,"up",x+w/2,y+h/2)
                    pump(self.a,self.b)
                ops=self.a.paint(tab,width=360,height=360)
                texts=[op[3] for op in ops if op[0]=="text"]
                self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"poker")
                self.assertEqual(texts.count("✦"),count)
                self.assertTrue(any("◆" in entry for entry in texts))
                click(self.a,self.aa,("option",48))
                click(self.b,self.ab,("option",48))
                row=self.aa.engine.session(sid)
                self.assertEqual(row["view"]["poker"]["board_count"],3)
                self.assertEqual(row["state"],self.ab.engine.session(sid)["state"])

    def test_poker_tournament_native_bets_and_two_station_convergence(self):
        sid=self._invite("poker",poker_hands="5");self._accept(sid);tab="game:"+sid
        def click(fake,arcade,action,width=700,height=560):
            fake.paint(tab,width=width,height=height)
            rect=next(r for r in arcade.tabs.hitboxes[tab]["rects"] if r[4]==action)
            x,y,w,h,_=rect
            self.assertTrue(0<=x<x+w<=width and 0<=y<y+h<=height)
            fake.pointer(tab,"down",x+w/2,y+h/2)
            fake.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)
            self.assertEqual(self.aa.engine.session(sid)["state"],self.ab.engine.session(sid)["state"])
        # The new game picker configures five tournament hands before inviting;
        # there is no longer a separate in-game 'start tournament' action.
        self.assertEqual(len(self.aa.engine.session(sid)["state"]),77)
        self.assertEqual(self.aa.engine.session(sid)["view"]["poker"]["phase"],"prebet")
        click(self.a,self.aa,("option",51),width=360,height=360)
        click(self.b,self.ab,("option",48),width=360,height=360)
        click(self.a,self.aa,("stand",0))
        click(self.b,self.ab,("stand",0))
        click(self.a,self.aa,("option",48))
        click(self.b,self.ab,("option",48))
        poker=self.aa.engine.session(sid)["view"]["poker"]
        self.assertEqual(poker["phase"],"between")
        self.assertEqual(sum(poker["stacks"]),200)
        click(self.a,self.aa,("option",54))
        self.assertEqual(self.aa.engine.session(sid)["view"]["poker"]["hand"],2)

    def test_poker_native_table_hides_opponents_but_keeps_plain_protocol_cards(self):
        sid=self._invite("poker")
        self._accept(sid)
        tab="game:"+sid
        row=self.aa.engine.session(sid)
        self.assertEqual(row["game_id"],16)
        self.assertEqual(len(row["state"]),55)
        # The on-wire snapshot remains the established clear 55-byte state.
        self.assertEqual(row["state"][3:13],bytes(c for hand in self.aa.engine.registry.by_id(16).decode_state(row["state"])["hands"] for c in hand))
        ops=self.a.paint(tab,width=700,height=560)
        labels=[op[3] for op in ops if op[0]=="text"]
        self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"],"poker")
        self.assertTrue(any(label.startswith("YOUR HAND  ·  ") and "TAP UP TO THREE TO DISCARD" in label for label in labels))
        self.assertEqual(labels.count("✦"),5)
        view=row["view"]
        own=view["poker"]["hands"][0]
        opponent=view["poker"]["hands"][1]
        for card in own["cards"]:
            self.assertIn(card["value"],labels)
            self.assertIn(card["suit"],labels)
        for card in opponent["cards"]:
            self.assertNotIn(card["value"]+card["suit"],labels)
        def click(action):
            self.a.paint(tab,width=700,height=560)
            rect=next(r for r in self.aa.tabs.hitboxes[tab]["rects"] if r[4]==action)
            x,y,w,h,_=rect
            self.a.pointer(tab,"down",x+w/2,y+h/2)
            self.a.pointer(tab,"up",x+w/2,y+h/2)
            pump(self.a,self.b)
        click(("toggle",0));click(("toggle",2))
        self.a.paint(tab,width=700,height=560)
        self.assertIn(("draw",5),[r[4] for r in self.aa.tabs.hitboxes[tab]["rects"]])
        click(("draw",5))
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        self.assertEqual(self.ab.engine.session(sid)["revision"],1)
        self.assertEqual(self.ab.engine.session(sid)["current_player"],"K7ABC")
        guest_ops=self.b.paint(tab,width=700,height=560)
        guest_labels=[op[3] for op in guest_ops if op[0]=="text"]
        self.assertTrue(any(label.startswith("YOUR HAND  ·  ") and "TAP UP TO THREE TO DISCARD" in label for label in guest_labels))
        self.assertEqual(guest_labels.count("✦"),5)

    def test_wayfarer_defaults_to_native_text_entry_with_optional_buttons(self):
        sid = self._invite("wayfarer")
        self._accept(sid)
        tab = "game:" + sid
        self.a.paint(tab, width=700, height=560)
        buttons = self.aa.tabs.hitboxes[tab]["rects"]
        self.assertTrue(any(rect[4] == "toggle-controls" for rect in buttons))
        self.assertFalse(any(rect[4] == "east" for rect in buttons))
        initial = self.aa.engine.session(sid)["state"]
        for char in "east 3":
            self.a.key(tab, char, text=char)
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.wayfarer_drafts[tab]["text"], "east 3")
        self.assertEqual(self.aa.engine.session(sid)["state"], initial)
        self.a.key(tab, "Backspace")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.wayfarer_drafts[tab]["text"], "east ")
        self.a.key(tab, "2", text="2")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.wayfarer_drafts[tab]["text"], "east 2")
        self.a.paint(tab, width=700, height=560)
        self.assertTrue(any(rect[4] == "text-send" for rect in self.aa.tabs.hitboxes[tab]["rects"]))
        self.a.key(tab, "Enter")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.wayfarer_drafts[tab]["text"], "")
        self.assertEqual(self.aa.engine.session(sid)["view"]["location"], 2)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 0)
        self.assertEqual(self.aa.engine.session(sid)["state"], self.ab.engine.session(sid)["state"])
        # Reopening or hiding the optional controls should not require RF.
        self._wayfarer_click(tab, "toggle-controls")
        self.a.paint(tab, width=700, height=560)
        self.assertTrue(any(rect[4] == "east" for rect in self.aa.tabs.hitboxes[tab]["rects"]))
        self._wayfarer_click(tab, "toggle-controls")
        self.a.paint(tab, width=700, height=560)
        self.assertFalse(any(rect[4] == "east" for rect in self.aa.tabs.hitboxes[tab]["rects"]))
        self.assertEqual(self.aa.engine.session(sid)["revision"], 0)

    def test_wayfarer_native_draft_does_not_transmit_until_commit(self):
        sid = self._invite("wayfarer")
        self._accept(sid)
        tab = "game:" + sid
        self.a.paint(tab, width=700, height=560)
        self.assertEqual(self.aa.tabs.hitboxes[tab]["kind"], "wayfarer")
        self.assertFalse(any(rect[4] == "east" for rect in self.aa.tabs.hitboxes[tab]["rects"]))
        # The button route is intentionally optional; old gesture tests opt in.
        self._wayfarer_click(tab, "toggle-controls")
        original = self.aa.engine.session(sid)["state"]
        for command in ("east", "east"):
            self.a.paint(tab, width=700, height=560)
            rect = next(rect for rect in self.aa.tabs.hitboxes[tab]["rects"] if rect[4] == command)
            x, y, w, h, _ = rect
            self.a.pointer(tab, "down", x+w/2, y+h/2)
            self.a.pointer(tab, "up", x+w/2, y+h/2)
            pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["state"], original)
        self.assertEqual(self.ab.engine.session(sid)["state"], original)
        self.assertEqual(self.aa.tabs.wayfarer_drafts[tab]["actions"], [1,1])
        self.a.paint(tab, width=700, height=560)
        rect = next(rect for rect in self.aa.tabs.hitboxes[tab]["rects"] if rect[4] == "send")
        x, y, w, h, _ = rect
        self.a.pointer(tab, "down", x+w/2, y+h/2)
        self.a.pointer(tab, "up", x+w/2, y+h/2)
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 0)
        self.assertEqual(self.aa.engine.session(sid)["state"], self.ab.engine.session(sid)["state"])
        self.assertEqual(self.aa.engine.session(sid)["view"]["location"], 2)
        # Walking remains local. The next *played* Search marks a radio
        # action and bundles the shared discovery without a Check in button.
        from radio_arcade.games.wayfarer import world_relic_slots, story_positions
        seed=int(sid,16)
        target=next(i for i in world_relic_slots(seed) if i not in story_positions(seed)[1])
        x,y=target%16,target//16
        route=(["east"]*(x-2) if x>=2 else ["west"]*(2-x)) + ["south"]*y
        for i in range(0,len(route),8):
            self.aa.engine.play_wayfarer(sid,", ".join(route[i:i+8]))
        self.assertEqual(self.aa.engine.session(sid)["revision"],0)
        self.assertEqual(self.aa.engine.session(sid)["view"]["pending_count"],0)
        self.a.paint(tab,width=700,height=560)
        actions=self.aa.tabs.hitboxes[tab]["rects"]
        self.assertFalse(any(rect[4]=="checkin" for rect in actions))
        self.assertTrue(any(rect[4]=="search" for rect in actions))
        rect=next(rect for rect in actions if rect[4]=="search")
        x,y,w,h,_=rect
        self.a.pointer(tab,"down",x+w/2,y+h/2)
        self.a.pointer(tab,"up",x+w/2,y+h/2)
        self.a.paint(tab,width=700,height=560)
        self.assertGreater(self.aa.engine.preview_wayfarer(sid,"search")["new_events"],0)
        rect=next(rect for rect in self.aa.tabs.hitboxes[tab]["rects"] if rect[4]=="send")
        x,y,w,h,_=rect
        self.a.pointer(tab,"down",x+w/2,y+h/2)
        self.a.pointer(tab,"up",x+w/2,y+h/2)
        pump(self.a,self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"],0)
        self.assertEqual(self.aa.engine.session(sid)["view"]["pending_count"],1)
        self.a.paint(tab,width=700,height=560)
        choices=self.aa.tabs.hitboxes[tab]["rects"]
        self.assertFalse(any(rect[4]=="checkin" for rect in choices))
        camp=next(rect for rect in choices if rect[4]=="camp")
        x,y,w,h,_=camp
        self.a.pointer(tab,"down",x+w/2,y+h/2)
        self.a.pointer(tab,"up",x+w/2,y+h/2)
        pump(self.a,self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"],1)
        self.assertEqual(self.aa.engine.session(sid)["state"],self.ab.engine.session(sid)["state"])
        self.assertEqual(self.aa.engine.registry.by_key("wayfarer").decode_state(
            self.aa.engine.session(sid)["state"])["scores"],[1,0])

    def test_hide_active_table_is_local_reversible_and_persists(self):
        from radio_arcade.store import SessionStore
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        before = (len(self.a.sent), len(self.b.sent))
        self.a.control(tab, "more", "hide")
        pump(self.a, self.b)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertTrue(self.aa.engine.session(sid)["hidden"])
        self.assertNotIn(tab, self.a.tabs)
        self.assertEqual(self.aa.tabs._category_rows("all"), [])
        self.assertEqual(self.aa.tabs._category_rows("active"), [])
        self.assertEqual([r["id"] for r in self.aa.tabs._category_rows("hidden")], [sid])
        self.assertFalse(self.ab.engine.session(sid)["hidden"])
        copy = SessionStore(self.temp_a.name + "/arcade-AG7SU.db")
        try:
            self.assertTrue(copy.is_hidden(sid))
        finally:
            copy.close()
        # Hidden games still process remote moves; they aren't forfeited.
        self.aa.engine.legal_action(sid, b"\x00")
        pump(self.a, self.b)
        self.ab.engine.legal_action(sid, b"\x04")
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 2)
        self.assertTrue(self.aa.engine.session(sid)["hidden"])
        self.a.control("arcade", "filter", "hidden")
        pump(self.a, self.b)
        self.assertEqual([r["id"] for r in self.a.find_control("arcade", "sessions")["rows"]], [sid])
        before = (len(self.a.sent), len(self.b.sent))
        self.a.control("arcade", "table-actions", "unhide")
        pump(self.a, self.b)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertFalse(self.aa.engine.session(sid)["hidden"])
        self.assertEqual(self.aa.tabs.filter, "all")
        self.assertEqual([r["id"] for r in self.aa.tabs._category_rows("active")], [sid])

    def test_hidden_table_canvas_restore_does_not_key_radio(self):
        sid = self._invite()
        self._accept(sid)
        self.a.control("game:" + sid, "more", "hide")
        pump(self.a, self.b)
        self.a.control("arcade", "actions", "hidden")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.filter, "hidden")
        before = (len(self.a.sent), len(self.b.sent))
        self._canvas_click(self.a, self.aa.tabs, "arcade", "unhide:" + sid,
                           width=700, height=620)
        self.assertFalse(self.aa.engine.session(sid)["hidden"])
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertEqual(self.aa.tabs.filter, "all")

    def test_find_players_cq_requires_explicit_transmit_and_confirmed_invite(self):
        before = (len(self.a.sent), len(self.b.sent))
        self.a.control("arcade", "actions", "find")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.lobby_view, "match")
        ops = self.a.paint("arcade", width=680, height=700)
        self.assertIn("FIND SOMEONE TO PLAY", [op[3] for op in ops if op[0] == "text"])
        self.assertTrue(any(a["id"] == "call-cq" for a in self.aa.tabs.action_hitboxes["arcade"]))
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.a.control("arcade", "match-scope", "tic-tac-toe")
        pump(self.a, self.b)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self._canvas_click(self.a, self.aa.tabs, "arcade", "call-cq", width=680, height=700)
        self.assertGreater(len(self.a.sent), before[0])
        cq = self.ab.engine.cq_requests()
        self.assertEqual(len(cq), 1)
        self.assertEqual(cq[0]["callsign"], "AG7SU")
        self.assertEqual(cq[0]["game"], "Tic-tac-toe")
        self.b.control("arcade", "actions", "find")
        pump(self.a, self.b)
        rows = self.b.find_control("arcade", "heard-cqs")["rows"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cells"][0], "AG7SU")
        before = (len(self.a.sent), len(self.b.sent))
        self.b.control("arcade", "heard-cqs", "AG7SU|1", "open")
        pump(self.a, self.b)
        self.assertEqual(len(self.b.asks), 1)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.b.answer_ask({"game":"tic-tac-toe"})
        pump(self.a, self.b)
        self.assertGreater(len(self.b.sent), before[1])
        self.assertTrue(any(row["status"] == "invited" and row["coordinator"] == "K7ABC"
                            for row in self.aa.engine.sessions()))

    def test_any_game_cq_answer_and_expired_request_is_not_invited(self):
        self.a.control("arcade", "actions", "find")
        pump(self.a, self.b)
        self.a.control("arcade", "call-cq")
        pump(self.a, self.b)
        requests = self.ab.engine.cq_requests()
        self.assertEqual(requests[0]["game"], "Any game")
        self.assertEqual(requests[0]["game_id"], 255)
        self.b.control("arcade", "actions", "find")
        pump(self.a, self.b)
        self.b.control("arcade", "heard-cqs", "AG7SU|255", "open")
        pump(self.a, self.b)
        self.assertEqual(len(self.b.asks), 1)
        self.ab.engine._cq_requests.clear()  # simulate expiry before confirmation
        before = len(self.b.sent)
        self.b.answer_ask({"game":"nim"})
        pump(self.a, self.b)
        self.assertEqual(len(self.b.sent), before)
        self.assertFalse(any(row["coordinator"] == "K7ABC" for row in self.aa.engine.sessions()))

    def test_lobby_appears_unfocused_without_transmission(self):
        self.assertIn("arcade", self.a.tabs)
        self.assertFalse(self.a.tabs["arcade"].get("focus", False))
        self.assertEqual(self.a.tabs["arcade"]["title"], "Radio Arcade")
        self.assertFalse(self.a.sent)
        self.assertEqual(self.a.errors, [])

    def test_new_invitation_acceptance_and_native_tictactoe_click(self):
        sid = self._invite()
        self.assertEqual(self.ab.engine.session(sid)["status"], "invited")
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=640, height=480)
        self.assertTrue(any(op[0] == "rect" for op in ops))
        x, y, size, _, _ = grid_geometry(640, 480, 3, 3)
        self.a.pointer(tab, "down", x + size / 2, y + size / 2)
        pump(self.a, self.b)
        for bridge in (self.aa, self.ab):
            self.assertEqual(bridge.engine.session(sid)["revision"], 1)
            self.assertEqual(bridge.engine.session(sid)["view"]["cells"][0], "X")
        self.assertNotIn(("tab.paint", -32603), self.a.errors)

    def test_native_and_specialized_games_offer_the_right_interface(self):
        # Native games are playable entirely in Ragtime. The full app remains
        # available from the lobby, but is not presented as a requirement.
        sid = self._invite("tic-tac-toe")
        self._accept(sid)
        native = self.a.tabs["game:" + sid]
        self.assertNotIn("full", [c.get("id") for c in native["toolbar"]])
        actions = self.a.find_control("arcade", "actions")
        self.assertIn("full", [item.get("id") for item in actions["items"]])

        # Specialized games clearly direct the operator to the full client.
        sid = self._invite("open-word-tiles")
        self._accept(sid)
        specialized = self.a.tabs["game:" + sid]
        more = next(c for c in specialized["toolbar"] if c.get("id") == "more")
        self.assertIn("full", [item.get("id") for item in more["items"]])
        self.assertTrue(
            any(
                "OPEN FULL GAME" in op[3]
                for op in self.a.paint("game:" + sid, width=760, height=560)
                if op[0] == "text"
            )
        )

    def test_connect_four_board_and_turn_validation(self):
        sid = self._invite("connect-four")
        self._accept(sid)
        tab = "game:" + sid
        self.a.paint(tab, width=640, height=580)
        x, y, cell, _, _ = grid_geometry(640, 580, 7, 6)
        self.a.pointer(tab, "down", x + 4.5 * cell, y + 3 * cell)
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 1)
        self.assertEqual(self.ab.engine.session(sid)["view"]["cells"][-3], "X")
        before = len(self.a.sent)
        self.a.pointer(tab, "down", x + 4.5 * cell, y + 3 * cell)
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), before)

    def test_rendering_and_refresh_are_read_only(self):
        sid = self._invite()
        self._accept(sid)
        before = len(self.a.sent)
        self.a.paint("game:" + sid)
        self.a.control("arcade", "actions", "refresh")
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), before)
        self.assertEqual(self.a.errors, [])

    def test_chat_and_close_reopen(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.a.control(tab, "panel", "chat")
        pump(self.a, self.b)
        assert any(c.get("id")=="chat-input" for c in self.a.tabs[tab]["side"])
        assert not any(c.get("id")=="chat-input" for c in self.a.tabs[tab]["bottom"])
        self.a.control(tab, "chat-input", "hello from native tab", "change")
        pump(self.a, self.b)
        self.a.control(tab, "send-chat")
        pump(self.a, self.b)
        self.assertTrue(
            any(
                "hello from native tab" in m["body"]
                for m in self.ab.engine.chat_history(sid)
            )
        )
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.assertNotIn(tab, self.a.tabs)
        self.a.control("arcade", "sessions", sid, "open")
        pump(self.a, self.b)
        self.assertIn(tab, self.a.tabs)

    def test_ragtime_notice_links_open_received_and_own_game_invites(self):
        """Legacy Ragtime notices still link to a game without card support."""
        self.pa.has_cards = False
        self.pb.has_cards = False
        sid = self._invite()
        tab = "game:" + sid
        self.assertNotIn(tab, self.b.tabs)
        outgoing = next(sent for sent in self.a.sent if sent.notice)
        before = (len(self.a.sent), len(self.b.sent))

        # A received note's Radio Arcade link selects the incoming table.
        self.b.open_notice(
            outgoing.data,
            sender="AG7SU",
            to="K7ABC",
            notice=outgoing.notice,
            path=outgoing.path,
        )
        pump(self.a, self.b)
        self.assertIn(tab, self.b.tabs)

        # Our own sent note reopens the table after the user closed its tab.
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.assertNotIn(tab, self.a.tabs)
        self.a.open_notice(
            outgoing.data, sender="AG7SU", to="K7ABC", notice=outgoing.notice, ours=True
        )
        pump(self.a, self.b)
        self.assertIn(tab, self.a.tabs)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.assertEqual(self.a.errors, [])
        self.assertEqual(self.b.errors, [])

    def test_notice_unknown_spoofed_or_malformed_opens_only_lobby(self):
        sid = self._invite()
        before = len(self.b.sent)
        known = self.ab.engine.session(sid)
        good = Packet(
            known["game_id"], Kind.INVITE, int(sid, 16), 1, 0, "AG7SU", "K7ABC"
        )
        bogus = [
            b"\x00",  # invalid compact packet
            b"not an Arcade record",
            encode(
                Packet(
                    good.game,
                    good.kind,
                    good.session + 1,
                    1,
                    0,
                    good.source,
                    good.destination,
                )
            ),  # session unknown
            encode(
                Packet(
                    255, good.kind, good.session, 1, 0, good.source, good.destination
                )
            ),  # different game
            encode(
                Packet(
                    good.game, good.kind, good.session, 1, 0, "N0EVIL", good.destination
                )
            ),  # forged inner sender
            encode(
                Packet(good.game, good.kind, good.session, 1, 0, good.source, "N0EVIL")
            ),  # wrong target
            encode_compact(Kind.ACTION, good.session, 1, 0, b"\x00"),
        ]
        for record in bogus:
            self.b.open_notice(record, sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertNotIn("game:" + sid, self.b.tabs)
        self.assertIn("arcade", self.b.tabs)
        self.assertEqual(len(self.b.sent), before)  # clicking never transmits
        self.assertEqual(self.b.errors, [])

    def test_fragmented_invitation_notice_uses_first_record_header(self):
        sid = self._invite()
        row = self.ab.engine.session(sid)
        base = encode(
            Packet(row["game_id"], Kind.INVITE, int(sid, 16), 1, 0, "AG7SU", "K7ABC")
        )
        record = encode(
            Packet(
                row["game_id"],
                Kind.INVITE,
                int(sid, 16),
                1,
                0,
                "AG7SU",
                "K7ABC",
                b"x" * (MAX_FRAME - len(base)),
            )
        )
        parts = fragment(record, 72)
        self.assertGreater(len(parts), 1)
        self.b.open_notice(parts[1], sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertNotIn("game:" + sid, self.b.tabs)
        self.b.open_notice(parts[0], sender="AG7SU", to="K7ABC")
        pump(self.a, self.b)
        self.assertIn("game:" + sid, self.b.tabs)
        self.assertEqual(self.b.errors, [])

    def test_new_game_uses_compact_dropdown_and_peer_only_invitation_form(self):
        self.a.control("arcade", "actions", "new")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.lobby_view, "games")
        self.assertEqual(self.a.asks, [])  # no form with dozens of radio buttons
        picker=self.a.find_control("arcade", "game-picker")
        self.assertEqual(picker["kind"],"choice")
        self.assertEqual({o["value"] for o in picker["options"]},
                         {g.key for g in self.aa.tabs._library_catalog()})
        self.a.control("arcade", "invite-game")
        pump(self.a, self.b)
        form=self.a.asks[-1]
        self.assertEqual(form.params["ok"], "Send invitation")
        self.assertEqual(form.field("peer")["label"], "Friend's callsign")
        self.assertIsNone(form.field("game"))
        self.assertIn("from chat",form.text)
        self.a.answer_ask(None)
        pump(self.a, self.b)
        self.assertFalse(self.a.sent)

    def test_browser_open_action_routes_to_same_session_without_transmission(self):
        from unittest.mock import patch
        sid=self._invite("open-word-tiles")
        self._accept(sid)
        tab="game:"+sid
        before=(len(self.a.sent),len(self.b.sent))
        with patch.object(self.aa,"open_web_window",return_value=True) as opened:
            self.a.control("arcade","actions","web")
            pump(self.a,self.b)
            opened.assert_called_with(None)
            self.a.control(tab,"more","web")
            pump(self.a,self.b)
            opened.assert_called_with(sid)
            self._canvas_click(self.a,self.aa.tabs,tab,"web",width=620,height=560)
            opened.assert_called_with(sid)
            # A second visible button in nonnative summary opens the web view.
            self.a.paint(tab,width=620,height=560)
            self.assertIn("web", [hit["id"] for hit in self.aa.tabs.action_hitboxes[tab]])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        self.assertEqual(self.a.tabs["arcade"]["toolbar"][0]["id"],"actions")
        self.assertIn("web",[item["id"] for item in self.a.find_control("arcade","actions")["items"]
                      if item.get("id")])

    def test_bridge_browser_uses_existing_loopback_server_and_validates_game(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        sid=self._invite()
        self.aa.enable_web=True
        self.aa.server=SimpleNamespace(server_port=54321)
        try:
            with patch("radio_arcade.ragtime_integration.webbrowser.open",return_value=True) as browser:
                self.assertTrue(self.aa.open_web_window(sid))
                browser.assert_called_once_with("http://127.0.0.1:54321/?session="+sid)
                self.assertTrue(self.aa.open_web_window())
                self.assertEqual(browser.call_args.args[0],"http://127.0.0.1:54321/")
                self.assertFalse(self.aa.open_web_window("0000000000000000"))
                self.assertEqual(browser.call_count,2)
        finally:
            self.aa.server=None
            self.aa.enable_web=False

    def test_specialized_full_game_handoff_selects_requested_match(self):
        self.a.invoke_menu("game:open-word-tiles", "K7ABC")
        pump(self.a, self.b)
        sid = self.aa.engine.sessions()[0]["id"]
        self.aa.tabs.show_game(sid)
        pump(self.a, self.b)
        more = self.a.find_control("game:" + sid, "more")
        self.assertIn("full", [item.get("id") for item in more["items"]])
        requested = []
        original = self.aa.raise_full_window
        try:
            self.aa.raise_full_window = lambda selected=None: requested.append(selected)
            self._canvas_click(self.a, self.aa.tabs, "game:" + sid, "full")
            pump(self.a, self.b)
        finally:
            self.aa.raise_full_window = original
        self.assertEqual(requested, [sid])

    def test_parallel_games_have_distinguishable_tabs_and_compact_table_rows(self):
        first = self._invite()
        self._accept(first)
        self.a.invoke_menu("game:tic-tac-toe", "K7ABC")
        pump(self.a, self.b)
        second = next(
            row["id"] for row in self.aa.engine.sessions() if row["id"] != first
        )
        self.aa.tabs.show_game(second)
        pump(self.a, self.b)
        for sid in (first, second):
            tab = "game:" + sid
            self.assertIn("Tic-tac-toe", self.a.tabs[tab]["title"])
            self.assertIn("#" + sid[-4:], self.a.tabs[tab]["title"])
        self.assertNotEqual(
            self.a.tabs["game:" + first]["title"],
            self.a.tabs["game:" + second]["title"],
        )
        table = self.a.find_control("arcade", "sessions")
        self.assertEqual(
            [col["label"] for col in table["columns"]], ["GAME TABLE · STATUS"]
        )
        self.assertEqual(len(table["rows"]), 2)
        for row in table["rows"]:
            self.assertEqual(len(row["cells"]), 1)
            self.assertIn("#" + row["id"][-4:], row["cells"][0])
        side_text = [
            c["label"] for c in self.a.tabs["game:" + first]["side"]
            if c.get("kind") == "label"
        ]
        self.assertIn("GAME PROGRESS", side_text)
        self.assertFalse(any(first in s for s in side_text))

    def test_incoming_invite_is_raised_above_games_waiting_for_your_turn(self):
        existing = self._invite()
        self._accept(existing)
        self.assertEqual(
            self.aa.engine.session(existing)["current_player"], "AG7SU"
        )
        self.b.invoke_menu("game:connect-four", "AG7SU")
        pump(self.a, self.b)
        received = next(
            row for row in self.aa.engine.sessions()
            if row["status"] == "invited"
            and row.get("coordinator") == "K7ABC"
        )
        self.assertEqual(self.aa.tabs._visible_sessions()[0]["id"], received["id"])
        self.aa.tabs.selected = None
        self.aa.tabs.changed()
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.selected, received["id"])
        table = self.a.find_control("arcade", "sessions")
        self.assertEqual(table["rows"][0]["id"], received["id"])
        table_actions = self.a.find_control("arcade", "table-actions")
        self.assertIn("accept", [item.get("id") for item in table_actions["items"]])
        self.a.control("arcade", "table-actions", "accept")
        pump(self.a, self.b)
        self.assertIn(
            self.aa.engine.session(received["id"])["status"], ("joining", "active")
        )

    def test_pending_table_copy_distinguishes_sent_and_received_invitations(self):
        sid = self._invite()
        self.ab.tabs.show_game(sid)
        pump(self.a, self.b)
        sent = [
            op[3] for op in self.a.paint("game:" + sid, width=900, height=540)
            if op[0] == "text"
        ]
        received = [
            op[3] for op in self.b.paint("game:" + sid, width=900, height=540)
            if op[0] == "text"
        ]
        self.assertIn("WAITING FOR K7ABC", sent)
        self.assertIn("INVITED BY AG7SU", received)
        self.assertTrue(any("return to chat" in item for item in sent))
        self.assertTrue(any("ACCEPT INVITATION" in item for item in received))

    def test_lobby_dashboard_library_and_quick_start(self):
        layout = self.a.tabs["arcade"]
        invite_menu = next(item for item in self.a.menu if item["id"] == "invite")
        menu_games = {item["id"] for item in invite_menu["items"]}
        self.assertIn("game:hexxagon", menu_games)
        self.assertNotIn("game:signal-siege", menu_games)
        self.assertIn("game:sea-warfare", menu_games)
        self.assertIsNotNone(layout.get("canvas"))
        self.assertEqual(self.a.find_control("arcade", "filter")["kind"], "choice")
        self.assertEqual(self.a.find_control("arcade", "sessions")["kind"], "table")
        self.a.paint("arcade", width=900, height=620)
        cards = self.aa.tabs.home_hitboxes["arcade"]
        self.assertGreaterEqual(len(cards), 6)
        x, y, w, h, game = next(card for card in cards if card[4] == "tic-tac-toe")
        self.a.pointer("arcade", "down", x + w / 2, y + h / 2)
        pump(self.a, self.b)
        self.assertEqual(len(self.a.asks), 1)
        self.a.answer_ask({"peer": "K7ABC"})
        pump(self.a, self.b)
        self.assertEqual(
            self.aa.engine.sessions()[0]["game_id"],
            1
            if game == "tic-tac-toe"
            else next(g.game_id for g in self.aa.engine.catalog() if g.key == game),
        )

        self.a.control("arcade", "lobby-view", "games")
        pump(self.a, self.b)
        game_table = self.a.find_control("arcade", "games")
        self.assertEqual(game_table["kind"], "table")
        self.assertNotIn("signal-siege", [r["id"] for r in game_table["rows"]])
        self.assertIn("hexxagon", [r["id"] for r in game_table["rows"]])

    def test_score_gossip_countdown_cancellation_visible_in_lobby_and_game(self):
        from unittest.mock import patch
        sid=self._invite()
        self._accept(sid)
        before=len(self.a.sent)
        with patch.object(self.aa.engine,"score_gossip_status",return_value={
                "status":"countdown","session_id":sid,"seconds_remaining":24}), \
             patch.object(self.aa.engine,"cancel_score_gossip",return_value=True) as cancel:
            self.aa.tabs.changed()
            pump(self.a,self.b)
            self.assertIsNotNone(self.a.find_control("arcade","cancel-score-gossip"))
            tab="game:"+sid
            self.assertIsNotNone(self.a.find_control(tab,"cancel-score-gossip"))
            self.assertIn("Score gossip in 24s",self.a.tabs[tab]["status"])
            self.a.control(tab,"cancel-score-gossip")
            pump(self.a,self.b)
            cancel.assert_called_once_with()
        self.assertEqual(len(self.a.sent),before)

    def test_actions_anchor_and_library_callout_reach_every_new_game(self):
        # The old toolbar placed Actions after a stretch on the right, but
        # the native popup opened to the left across the full toolbar.
        layout=self.a.tabs["arcade"]
        self.assertEqual(layout["toolbar"][0]["id"],"actions")
        self.assertEqual(layout["toolbar"][1]["id"],"filter")
        self.assertEqual(self.aa.tabs.lobby_view,"tables")
        before=len(self.a.sent)
        self._canvas_click(self.a,self.aa.tabs,"arcade","library",width=900,height=620)
        self.assertEqual(self.aa.tabs.lobby_view,"games")
        games=self.a.find_control("arcade","games")
        self.assertIsNotNone(games)
        names={r["id"] for r in games["rows"]}
        self.assertTrue({"dots-and-boxes","uno","poker","world-conquest","wayfarer"} <= names)
        self.assertEqual(names,{game.key for game in self.aa.tabs._library_catalog()})
        self.assertEqual(len(self.a.sent),before)  # browsing is local UI
        # On-screen paging exposes the games absent from the original six cards.
        self.a.paint("arcade",width=900,height=620)
        self.assertIn("library-next",[r["id"] for r in self.aa.tabs.action_hitboxes["arcade"]])
        self._canvas_click(self.a,self.aa.tabs,"arcade","library-next",width=900,height=620)
        self.assertGreater(self.aa.tabs.library_page,0)
        self.a.paint("arcade",width=900,height=620)
        visible={r[4] for r in self.aa.tabs.home_hitboxes["arcade"]}
        self.assertIn("wayfarer",visible)
        self.assertEqual(len(self.a.sent),before)
        x,y,w,h,_=next(r for r in self.aa.tabs.home_hitboxes["arcade"] if r[4]=="wayfarer")
        self.a.pointer("arcade","down",x+w/2,y+h/2)
        pump(self.a,self.b)
        self.assertEqual(len(self.a.asks),1)  # Wayfarer invite can be configured
        self.assertEqual(len(self.a.sent),before)
        self.a.cancel_ask()
        pump(self.a,self.b)
        self._canvas_click(self.a,self.aa.tabs,"arcade","library-back",width=900,height=620)
        self.assertEqual(self.aa.tabs.lobby_view,"tables")
        self.a.control("arcade","actions","games")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.lobby_view,"games")
        self.assertEqual(len(self.a.sent),before)

    def test_more_games_link_is_clickable_in_short_tabs_and_exposes_every_game(self):
        """No dead callout when preview cards fill the remaining canvas height."""
        catalog={g.key for g in self.aa.tabs._library_catalog()}
        before=(len(self.a.sent),len(self.b.sent))
        for width,height in ((900,560),(530,520),(360,460)):
            with self.subTest(width=width,height=height):
                self.aa.tabs.lobby_view="tables"
                self.aa.tabs._layout("arcade",self.aa.tabs._lobby_layout())
                pump(self.a,self.b)
                self.a.paint("arcade",width=width,height=height)
                more=next((hit for hit in self.aa.tabs.action_hitboxes["arcade"]
                           if hit["id"]=="library"),None)
                self.assertIsNotNone(more)
                x,y,w,h=more["rect"]
                self.assertLessEqual(y+h,height)
                self.a.pointer("arcade","down",x+w/2,y+h/2)
                self.a.pointer("arcade","up",x+w/2,y+h/2)
                pump(self.a,self.b)
                self.assertEqual(self.aa.tabs.lobby_view,"games")
                table=self.a.find_control("arcade","games")
                picker=self.a.find_control("arcade","game-picker")
                self.assertEqual(table["kind"],"table")
                self.assertEqual(picker["kind"],"choice")
                self.assertEqual({r["id"] for r in table["rows"]},catalog)
                self.assertEqual({o["value"] for o in picker["options"]},catalog)
                self.assertEqual(self.a.asks,[])
                self.assertEqual((len(self.a.sent),len(self.b.sent)),before)

    def test_game_library_rows_and_dropdown_launch_selected_game_without_radio_list(self):
        self.a.control("arcade","actions","new")
        pump(self.a,self.b)
        catalog={g.key for g in self.aa.tabs._library_catalog()}
        picker=self.a.find_control("arcade","game-picker")
        self.assertEqual({o["value"] for o in picker["options"]},catalog)
        before=(len(self.a.sent),len(self.b.sent))
        # This once vanished into the other 'games' branch of the dispatcher.
        self.a.control("arcade","games","world-conquest","select")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.selected_game,"world-conquest")
        self.assertEqual(self.a.find_control("arcade","game-picker")["value"],"world-conquest")
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        self.a.control("arcade","invite-game")
        pump(self.a,self.b)
        self.assertEqual(len(self.a.asks),1)
        question=self.a.asks[-1]
        self.assertIsNone(question.field("game"))
        self.assertIsNotNone(question.field("world_rules"))
        self.a.cancel_ask()
        pump(self.a,self.b)
        # The combobox changes game without opening a dialog or sending RF.
        self.a.control("arcade","game-picker","poker","change")
        pump(self.a,self.b)
        self.assertEqual(self.aa.tabs.selected_game,"poker")
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        self.a.control("arcade","invite-game")
        pump(self.a,self.b)
        self.assertIsNone(self.a.asks[-1].field("game"))
        self.assertIsNotNone(self.a.asks[-1].field("poker_variant"))
        self.a.answer_ask({"peer":"K7ABC","poker_variant":"holdem","poker_hands":"5"})
        pump(self.a,self.b)
        self.assertEqual(self.ab.engine.sessions()[0]["game_id"],16)
        self.assertNotEqual((len(self.a.sent),len(self.b.sent)),before)

    def test_lobby_counters_open_matching_game_lists_without_transmitting(self):
        first = self._invite()
        # An outgoing invitation is waiting for the other station, while the
        # recipient sees it in Invitations (not in their own waiting games).
        first_tab = "game:" + first
        totals_a = {mode: len(self.aa.tabs._category_rows(mode))
                    for mode in ("active", "turn", "waiting", "invites", "history")}
        totals_b = {mode: len(self.ab.tabs._category_rows(mode))
                    for mode in ("active", "turn", "waiting", "invites", "history")}
        self.assertEqual(totals_a, dict(active=0, turn=0, waiting=1, invites=0, history=0))
        self.assertEqual(totals_b, dict(active=0, turn=0, waiting=0, invites=1, history=0))
        before = (len(self.a.sent), len(self.b.sent))
        self.b.paint("arcade", width=500, height=700)
        self._canvas_click(self.b, self.ab.tabs, "arcade", "filter:invites",
                           width=500, height=700)
        self.assertEqual(self.ab.tabs.filter, "invites")
        self.assertEqual(self.ab.tabs.lobby_view, "tables")
        self.assertEqual([r["id"] for r in self.b.find_control("arcade", "sessions")["rows"]], [first])
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        labels = [op[3] for op in self.b.paint("arcade", width=500, height=700)
                  if op[0] == "text"]
        self.assertIn("INVITATIONS · 1", labels)
        self.assertIn("Tic-tac-toe", labels)
        self.assertIn("WITH AG7SU · MATCH #" + first[-4:], labels)
        self.b.close_tab(first_tab) if first_tab in self.b.tabs else None
        self._canvas_click(self.b, self.ab.tabs, "arcade", "open:" + first,
                           width=500, height=700)
        self.assertIn(first_tab, self.b.tabs)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self._accept(first)
        self.assertEqual(len(self.aa.tabs._category_rows("active")), 1)
        self.assertEqual(len(self.aa.tabs._category_rows("turn")), 1)
        self.assertEqual(len(self.ab.tabs._category_rows("waiting")), 1)
        # The existing native filter dropdown and counter use the same state.
        self.a.control("arcade", "filter", "active")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.filter, "active")
        self.assertEqual([r["id"] for r in self.a.find_control("arcade", "sessions")["rows"]], [first])

    def test_my_turn_counter_lists_multiple_games_and_opens_the_chosen_one(self):
        first = self._invite()
        self._accept(first)
        second = self._invite("connect-four")
        self._accept(second)
        self.assertEqual(len(self.aa.tabs._category_rows("turn")), 2)
        self.a.paint("arcade", width=700, height=720)
        before = (len(self.a.sent), len(self.b.sent))
        self._canvas_click(self.a, self.aa.tabs, "arcade", "filter:turn",
                           width=700, height=720)
        self.assertEqual(self.aa.tabs.filter, "turn")
        self.assertEqual(self.a.find_control("arcade", "filter")["value"], "turn")
        rows = self.a.find_control("arcade", "sessions")["rows"]
        self.assertEqual({r["id"] for r in rows}, {first, second})
        self.a.close_tab("game:" + second)
        pump(self.a, self.b)
        self._canvas_click(self.a, self.aa.tabs, "arcade", "open:" + second,
                           width=700, height=720)
        self.assertIn("game:" + second, self.a.tabs)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.aa.engine.legal_action(first, b"\x00")
        pump(self.a, self.b)
        self.assertEqual({r["id"] for r in self.aa.tabs._category_rows("turn")}, {second})
        self.assertEqual({r["id"] for r in self.aa.tabs._category_rows("waiting")}, {first})

    def test_canvas_typography_hierarchy_fits_narrow_and_standard_tabs(self):
        # Early versions drew metadata in 10px fonts and cropped copy using
        # fixed character counts regardless of actual font size.
        self.assertEqual(_arcade_fit("N0LBB", 150, 16, bold=True), "N0LBB")
        self.assertTrue(_arcade_fit("A very long game title to fit", 65, 18, bold=True).endswith("…"))
        for width in (320, 500, 820):
            ops = self.a.paint("arcade", width=width, height=700)
            history = []
            font = None
            for op in ops:
                if op[0] == "font":
                    font = op[1]
                elif op[0] == "text":
                    history.append((op[3], font))
            self.assertGreaterEqual(next(size for label,size in history if label == "RADIO ARCADE"), 24)
            self.assertGreaterEqual(next(size for label,size in history if label == "MY TURN"), 13)
            self.assertGreaterEqual(next(size for label,size in history if label == "+  NEW GAME"), 15)
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=530, height=560)
        self.assertTrue(any(op[0] == "text" and op[3] == "REV 0" and op[4] == "ne"
                            for op in ops))
        self.a.control("arcade", "filter", "turn")
        pump(self.a,self.b)
        ops = self.a.paint("arcade", width=510, height=670)
        font = None
        texts = {}
        for op in ops:
            if op[0] == "font":
                font = op[1]
            elif op[0] == "text":
                texts[op[3]] = font
        self.assertGreaterEqual(texts["Tic-tac-toe"], 18)
        self.assertGreaterEqual(texts["WITH K7ABC · MATCH #" + sid[-4:]], 16)
        self.assertGreaterEqual(texts["Your move"], 14)
        self.assertGreaterEqual(texts["OPEN TABLE ›"], 15)

    def test_lobby_counter_keyboard_and_narrow_hit_targets(self):
        for width in (320, 360, 500, 820):
            self.a.paint("arcade", width=width, height=600)
            targets = [a for a in self.aa.tabs.action_hitboxes["arcade"]
                       if a["id"].startswith("filter:")]
            self.assertEqual(len(targets), 5)
            for target in targets:
                x, y, w, h = target["rect"]
                self.assertGreaterEqual(x, 0)
                self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + w, width)
                self.assertLessEqual(y + h, 600)
        before = len(self.a.sent)
        self.a.key("arcade", "Tab")  # New game
        self.a.key("arcade", "Tab")  # Find players
        self.a.key("arcade", "Tab")  # In play
        self.a.key("arcade", "Tab")  # My turn
        self.a.key("arcade", "Enter")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.filter, "turn")
        self.assertEqual(self.a.find_control("arcade", "filter")["value"], "turn")
        self.assertEqual(len(self.a.sent), before)

    def test_my_turn_pending_move_moves_to_waiting_and_zero_count_is_actionable(self):
        sid = self._invite()
        self._accept(sid)
        self.aa.engine.legal_action(sid, b"\x00")
        pump(self.a, self.b)
        self.assertEqual([r["id"] for r in self.ab.tabs._category_rows("turn")], [sid])
        self.b.hold("paused")
        self.ab.engine.legal_action(sid, b"\x04")
        pump(self.a, self.b)
        self.assertEqual(self.ab.tabs._category_rows("turn"), [])
        self.assertEqual([r["id"] for r in self.ab.tabs._category_rows("waiting")], [sid])
        self._canvas_click(self.b, self.ab.tabs, "arcade", "filter:turn",
                           width=620, height=610)
        self.assertEqual(self.ab.tabs.filter, "turn")
        labels = [op[3] for op in self.b.paint("arcade", width=620, height=610)
                  if op[0] == "text"]
        self.assertIn("NO GAMES IN THIS CATEGORY", labels)
        self.assertEqual(self.b.find_control("arcade", "sessions")["rows"], [])
        self._canvas_click(self.b, self.ab.tabs, "arcade", "filter:waiting",
                           width=620, height=610)
        self.assertEqual([r["id"] for r in self.b.find_control("arcade", "sessions")["rows"]], [sid])
        self.b.release()
        pump(self.a, self.b)
        self.assertEqual(self.ab.engine.session(sid)["revision"], 2)

    def test_lobby_dashboard_stays_inside_narrow_canvas(self):
        self.a.paint("arcade", width=360, height=480)
        cards = self.aa.tabs.home_hitboxes["arcade"]
        self.assertTrue(cards)
        for x, y, width, height, _game in cards:
            self.assertGreaterEqual(x, 0)
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(x + width, 360)
            self.assertLessEqual(y + height, 480)

    def test_arcade_visual_identity_is_in_native_canvas(self):
        # Ragtime owns the tabs/controls, while the canvas keeps Arcade's
        # own midnight/mint/violet visual language in either Ragtime theme.
        self.assertEqual(self.a.tabs["arcade"]["canvas"]["background"], ARCADE["bg"])
        before = len(self.a.sent)
        for dark in (False, True):
            self.a.set_theme(dark=dark)
            pump(self.a, self.b)
            ops = self.a.paint("arcade", width=900, height=720)
            self.assertTrue(
                any(
                    op[0] == "brush" and isinstance(op[1], dict) and "linear" in op[1]
                    for op in ops
                )
            )
            self.assertIn("RADIO ARCADE", [op[3] for op in ops if op[0] == "text"])
            self.assertIn("CHOOSE YOUR GAME", [op[3] for op in ops if op[0] == "text"])
            self.assertTrue(
                any(op[0] == "brush" and op[1] == ARCADE["mint"] for op in ops)
            )
        self.assertEqual(len(self.a.sent), before)
        self.assertEqual(self.a.errors, [])

        sid = self._invite("hexxagon")
        self._accept(sid)
        tab = "game:" + sid
        self.assertEqual(self.a.tabs[tab]["canvas"]["background"], ARCADE["bg"])
        ops = self.a.paint(tab, width=800, height=640)
        strings = [op[3] for op in ops if op[0] == "text"]
        self.assertIn("Hexxagon", strings)
        self.assertTrue(any("RADIO ARCADE" in s for s in strings))
        self.assertTrue(any("YOUR MOVE" in s for s in strings))
        self.assertTrue(
            any(op[0] == "brush" and op[1] == ARCADE["violet"] for op in ops)
        )
        self.assertEqual(self.a.errors, [])

    def test_dashboard_continue_game_opens_existing_tab_without_radio_send(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.assertNotIn(tab, self.a.tabs)
        before = (len(self.a.sent), len(self.b.sent))
        self.a.paint("arcade", width=900, height=850)
        previews = self.aa.tabs.home_session_hitboxes
        self.assertEqual([hit[4] for hit in previews], [sid])
        x, y, width, height, _sid = previews[0]
        self.a.pointer("arcade", "down", x + width / 2, y + height / 2)
        pump(self.a, self.b)
        self.assertIn(tab, self.a.tabs)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)

    def test_native_nim_board_and_slider_action(self):
        sid = self._invite("nim")
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=720, height=560)
        self.assertTrue(any(op[0] == "circle" or op[0] == "ellipse" for op in ops))
        hit = self.aa.tabs.hitboxes[tab]
        x, y, w, h = hit["rects"][1]
        self.a.pointer(tab, "down", x + w / 2, y + h / 2)
        pump(self.a, self.b)
        slider = self.a.find_control(tab, "nim-amount")
        self.assertEqual(slider["kind"], "slider")
        self.a.control(tab, "nim-amount", 2, "done")
        self.a.control(tab, "nim-take")
        pump(self.a, self.b)
        for bridge in (self.aa, self.ab):
            row = bridge.engine.session(sid)
            self.assertEqual(row["revision"], 1)
            self.assertEqual(row["view"]["piles"], [1, 1, 5, 7])
        self.assertEqual(self.a.errors, [])

    def test_hexxagon_guidance_never_overlaps_status_banner(self):
        sid = self._invite("hexxagon")
        self._accept(sid)
        tab = "game:" + sid
        # Regression for the reported 1477px-wide screenshot: the banner
        # extends down to y=122, so text starting at y=116 crossed its border.
        for height in (166, 235, 520, 750):
            ops = self.a.paint(tab, width=1477, height=height)
            hints = [op for op in ops if op[0] == "text" and (
                "Select a piece" in op[3] or "Expand the game area" in op[3])]
            self.assertEqual(len(hints), 1, (height, hints))
            self.assertEqual(hints[0][2], HEX_GUIDE_Y)
            self.assertGreaterEqual(hints[0][2], 122 + 10)
            hit = self.aa.tabs.hitboxes.get(tab)
            if height < 250:
                self.assertIsNone(hit)
                self.assertIn("Expand the game area", hints[0][3])
            else:
                self.assertEqual(hit["kind"], "hex")
                centres, radius = hit["centres"], hit["radius"]
                self.assertGreaterEqual(min(y - radius for _, y in centres.values()), HEX_BOARD_TOP - .1)
                self.assertLessEqual(max(y + radius for _, y in centres.values()), height - 22 + .1)

    def test_nim_guidance_and_tiny_canvas_do_not_overlap_banner(self):
        sid = self._invite("nim")
        self._accept(sid)
        tab = "game:" + sid
        for height in (166, 290, 560):
            ops = self.a.paint(tab, width=750, height=height)
            hints = [op for op in ops if op[0] == "text" and (
                "Select a pile" in op[3] or "Expand the game area" in op[3])]
            self.assertEqual(len(hints), 1)
            self.assertEqual(hints[0][2], HEX_GUIDE_Y)
            self.assertGreater(hints[0][2], 122)
            self.assertEqual(self.aa.tabs.hitboxes.get(tab) is None, height < 330)

    def test_native_hexxagon_board_selects_and_moves(self):
        sid = self._invite("hexxagon")
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=820, height=640)
        self.assertTrue(any(op[0] == "polygon" for op in ops))
        hit = self.aa.tabs.hitboxes[tab]
        source, target = hit["legal"][0]
        sx, sy = hit["centres"][source]
        tx, ty = hit["centres"][target]
        self.a.pointer(tab, "down", sx, sy)
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.hex_source[tab], source)
        self.a.pointer(tab, "down", tx, ty)
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 1)
        self.assertEqual(self.ab.engine.session(sid)["revision"], 1)
        self.assertNotIn(tab, self.aa.tabs.hex_source)
        self.assertEqual(self.a.errors, [])

    def test_native_signal_siege_card_controls(self):
        # Retained for existing matches and future development, despite
        # being hidden from the new-game picker.
        sid = self.aa.engine.create_game("signal-siege", peer="K7ABC")
        pump(self.a, self.b)
        self.aa.tabs.show_game(sid)
        pump(self.a, self.b)
        self._accept(sid)
        tab = "game:" + sid
        ops = self.a.paint(tab, width=820, height=560)
        self.assertTrue(any(op[0] == "rect" for op in ops))
        self.assertEqual(self.a.find_control(tab, "siege-card")["kind"], "choice")
        before = self.aa.engine.session(sid)["view"]["boss_hp"]
        self.a.control(tab, "siege-card", 0)
        self.a.control(tab, "siege-target", 0)
        self.a.control(tab, "siege-play")
        pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)["revision"], 1)
        self.assertEqual(self.aa.engine.session(sid)["view"]["boss_hp"], before - 3)
        self.assertEqual(self.ab.engine.session(sid)["view"]["boss_hp"], before - 3)

    def test_game_panels_expose_overview_moves_chat_and_guide(self):
        sid = self._invite()
        self._accept(sid)
        self.aa.engine.legal_action(sid, b"\x00")
        pump(self.a, self.b)
        tab = "game:" + sid
        self.a.control(tab, "panel", "moves")
        pump(self.a, self.b)
        self.assertEqual(self.a.find_control(tab, "move-history")["kind"], "table")
        self.assertEqual(len(self.a.find_control(tab, "move-history")["rows"]), 1)
        before=len(self.a.sent)
        self.a.control(tab, "move-history", "1", "pick")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.selected_move_revisions[tab],1)
        self.assertEqual(len(self.a.sent),before)
        descriptions=[c["label"] for c in self.a.tabs[tab]["side"] if c["kind"]=="label"]
        self.assertIn("FULL MOVE DESCRIPTION",descriptions)
        self.assertTrue(any("AG7SU" in part for part in descriptions))
        self.a.control(tab, "panel", "chat")
        pump(self.a,self.b)
        self.a.control(tab, "chat-input", "hello panel", "change")
        pump(self.a, self.b)
        self.a.control(tab, "send-chat")
        pump(self.a, self.b)
        self.a.control(tab, "panel", "chat")
        pump(self.a, self.b)
        self.assertIsNotNone(self.a.find_control(tab, "chat-history"))
        self.a.control(tab, "panel", "guide")
        pump(self.a, self.b)
        self.assertIsNone(self.a.find_control(tab, "game-guide"))  # single-line list replaced
        labels = [c["label"] for c in self.a.tabs[tab]["side"] if c["kind"] == "label"]
        self.assertIn("HOW TO PLAY", labels)
        self.assertTrue(any("1. " in part for part in labels))
        self.assertTrue(all(len(part.encode("utf-8")) <= 200 for part in labels))
        self.a.control(tab, "panel", "overview")
        pump(self.a, self.b)
        self.assertEqual(self.a.find_control(tab, "players")["kind"], "table")

    def test_lobby_filter_shows_received_invites(self):
        sid = self._invite()
        self.b.control("arcade", "filter", "invites")
        pump(self.a, self.b)
        table = self.b.find_control("arcade", "sessions")
        self.assertEqual([r["id"] for r in table["rows"]], [sid])
        self.b.control("arcade", "filter", "active")
        pump(self.a, self.b)
        self.assertEqual(self.b.find_control("arcade", "sessions")["rows"], [])

    def test_received_chat_shows_unread_count_until_chat_panel_is_opened(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid

        self.ab.engine.send_chat(sid, "A message while the other station is away")
        pump(self.a, self.b)
        panel = self.a.find_control(tab, "panel")
        labels = [option["label"] for option in panel["options"]]
        self.assertIn("Chat (1)", labels)

        # Closing a tab does not count as reading its messages.
        self.a.close_tab(tab)
        pump(self.a, self.b)
        self.a.control("arcade", "sessions", sid, "open")
        pump(self.a, self.b)
        panel = self.a.find_control(tab, "panel")
        self.assertIn("Chat (1)", [option["label"] for option in panel["options"]])

        self.a.control(tab, "panel", "chat")
        pump(self.a, self.b)
        panel = self.a.find_control(tab, "panel")
        self.assertIn("Chat", [option["label"] for option in panel["options"]])
        self.assertNotIn("Chat (1)", [option["label"] for option in panel["options"]])

        self.ab.engine.send_chat(sid, "A message while chat is open")
        pump(self.a, self.b)
        panel = self.a.find_control(tab, "panel")
        self.assertNotIn("Chat (1)", [option["label"] for option in panel["options"]])
        history = self.a.find_control(tab, "chat-history")
        # A native wxListBox cannot word-wrap. The message is now split over
        # multiple short visible rows rather than clipped to one long row.
        self.assertIn("A message while chat is open",
                      " ".join(row["label"] for row in history["rows"]))
        self.assertTrue(all(len(row["label"]) <= 29 for row in history["rows"]))

    def test_new_game_cta_hover_keyboard_and_release_outside(self):
        ops = self.a.paint("arcade", width=620, height=560)
        self.assertIn("+  NEW GAME", [op[3] for op in ops if op[0] == "text"])
        self.assertTrue(self.a.tabs["arcade"]["canvas"]["hover"])
        self.assertTrue(self.a.tabs["arcade"]["canvas"]["keys"])
        action = next(a for a in self.aa.tabs.action_hitboxes["arcade"] if a["id"] == "new")
        x, y, w, h = action["rect"]
        self.assertLessEqual(x + w, 620)
        self.assertLessEqual(y + h, 560)
        before = len(self.a.sent)
        self.a.pointer("arcade", "move", x + w / 2, y + h / 2)
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.action_hover["arcade"], "new")
        self.assertEqual(len(self.a.sent), before)
        self.a.pointer("arcade", "down", x + 3, y + 3)
        self.a.pointer("arcade", "up", 10, 10)
        pump(self.a, self.b)
        self.assertEqual(self.a.asks, [])
        # The New Game control is already focused by the initial mouse-down;
        # Enter activates it, while Tab now cycles into the new stat filters.
        self.a.key("arcade", "Enter")
        pump(self.a, self.b)
        self.assertEqual(self.aa.tabs.lobby_view,"games")
        self.assertEqual(self.a.asks,[])  # navigation never sends or pops a radio list
        self.assertIsNotNone(self.a.find_control("arcade","game-picker"))
        self.a.control("arcade","invite-game")
        pump(self.a,self.b)
        self.assertEqual(len(self.a.asks),1)
        self.a.cancel_ask()
        pump(self.a, self.b)
        self.assertEqual(len(self.a.sent), before)

    def test_lobby_prioritizes_incoming_invitation_above_game_library(self):
        sid = self._invite()
        ops = self.b.paint("arcade", width=500, height=650)
        words = [op[3] for op in ops if op[0] == "text"]
        self.assertIn("NEW GAME INVITATION", words)
        self.assertIn("ACCEPT INVITATION", words)
        action = next(a for a in self.ab.tabs.action_hitboxes["arcade"]
                      if a["id"] == "accept" and a["sid"] == sid)
        self.assertLessEqual(action["rect"][1] + action["rect"][3], 350)
        self.assertLessEqual(action["rect"][0] + action["rect"][2], 500)
        self._canvas_click(self.b, self.ab.tabs, "arcade", "accept",
                           width=500, height=650)
        self.assertIn("game:" + sid, self.b.tabs)
        self.assertNotEqual(self.ab.engine.session(sid)["status"], "invited")

    def test_branded_invitation_and_native_more_fallback(self):
        sid = self._invite()
        tab = "game:" + sid
        self.ab.tabs.show_game(sid)
        pump(self.a, self.b)
        ops = self.b.paint(tab, width=510, height=500)
        self.assertIn("ACCEPT INVITATION", [op[3] for op in ops if op[0] == "text"])
        actions = self.ab.tabs.action_hitboxes[tab]
        self.assertIn("accept", [a["id"] for a in actions])
        more = self.b.find_control(tab, "more")
        self.assertIn("accept", [item.get("id") for item in more["items"]])
        self._canvas_click(self.b, self.ab.tabs, tab, "accept", width=510, height=500)
        self.assertNotEqual(self.ab.engine.session(sid)["status"], "invited")
        before = len(self.b.sent)
        # Stale hitboxes or a second click must not send a second acceptance.
        self.b.pointer(tab, "down", 55, 310)
        self.b.pointer(tab, "up", 55, 310)
        pump(self.a, self.b)
        self.assertEqual(len(self.b.sent), before)

    def test_resync_is_explicit_and_feedback_does_not_claim_confirmation(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.assertIsNotNone(self.b.find_control(tab, "sync"))
        self.assertFalse(self.a.paint(tab, width=640, height=480) is None)
        before = (len(self.a.sent), len(self.b.sent))
        self.b.paint(tab, width=640, height=480)
        pump(self.a, self.b)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.b.hold("paused")
        self.b.control(tab, "sync")
        pump(self.a, self.b)
        self.assertGreater(len(self.b.sent), before[1])
        self.assertIsNotNone(self.ab.tabs.sync_feedback.get(tab))
        ops = self.b.paint(tab, width=640, height=480)
        self.assertTrue(any("SYNC REQUEST QUEUED" in op[3] for op in ops if op[0] == "text"))
        self.b.release()
        pump(self.a, self.b)

    def test_provisional_guest_move_is_translucent_until_commit(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.aa.engine.legal_action(sid, bytes((0,)))
        pump(self.a, self.b)
        self.assertEqual(self.ab.engine.session(sid)["current_player"], "K7ABC")
        self.b.hold("paused")
        before = len(self.a.sent)
        self.ab.engine.legal_action(sid, bytes((4,)))
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertEqual(row["revision"], 1)
        self.assertIsNotNone(row["pending_action"])
        self.assertEqual(row["view"]["cells"][4], " ")
        self.assertEqual(row["provisional_view"]["cells"][4], "O")
        ops = self.b.paint(tab, width=640, height=480)
        self.assertTrue(any("MOVE PROVISIONAL" in op[3] for op in ops if op[0] == "text"))
        self.assertTrue(any(op[0] == "pen" and op[1] == "#fbbf247e" for op in ops))
        self.assertEqual(len(self.a.sent), before)
        self.b.release()
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertEqual(row["revision"], 2)
        self.assertIsNone(row["pending_action"])
        self.assertNotIn("provisional_view", row)
        self.assertEqual(row["view"]["cells"][4], "O")
        ops = self.b.paint(tab, width=640, height=480)
        self.assertFalse(any("MOVE PROVISIONAL" in op[3] for op in ops if op[0] == "text"))

    def test_nim_pending_stones_fade_until_commit(self):
        sid = self._invite("nim")
        self._accept(sid)
        tab = "game:" + sid
        first = self.aa.engine.session(sid)["view"]["piles"]
        source = next(i for i, count in enumerate(first) if count > 0)
        self.aa.engine.legal_action(sid, bytes((source, 1)))
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertEqual(row["current_player"], "K7ABC")
        pile = next(i for i, count in enumerate(row["view"]["piles"]) if count > 0)
        self.b.hold("paused")
        self.ab.engine.legal_action(sid, bytes((pile, 1)))
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertIsNotNone(row.get("provisional_view"))
        self.assertEqual(row["provisional_view"]["piles"][pile], row["view"]["piles"][pile] - 1)
        ops = self.b.paint(tab, width=640, height=560)
        self.assertTrue(any(op[0] == "brush" and op[1] == "#070b12a3" for op in ops))
        self.assertTrue(any("pending" in op[3] for op in ops if op[0] == "text"))
        self.b.release()
        pump(self.a, self.b)
        self.assertIsNone(self.ab.engine.session(sid).get("pending_action"))

    def test_hexxagon_pending_conversion_is_translucent(self):
        from radio_arcade.games.hexxagon import pack_move as pack_hex_move
        sid = self._invite("hexxagon")
        self._accept(sid)
        tab = "game:" + sid
        row = self.aa.engine.session(sid)
        choice = row["view"]["legal_moves"][0]
        self.aa.engine.legal_action(sid, pack_hex_move(*choice))
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertEqual(row["current_player"], "K7ABC")
        choice = row["view"]["legal_moves"][0]
        self.b.hold("paused")
        self.ab.engine.legal_action(sid, pack_hex_move(*choice))
        pump(self.a, self.b)
        row = self.ab.engine.session(sid)
        self.assertIsNotNone(row.get("provisional_view"))
        original = {c["id"]: c["owner"] for c in row["view"]["cells"]}
        self.assertTrue(any(original[c["id"]] != c["owner"] for c in row["provisional_view"]["cells"]))
        ops = self.b.paint(tab, width=640, height=600)
        self.assertTrue(any(op[0] == "pen" and op[1] == "#fbbf2499" for op in ops))
        self.b.release()
        pump(self.a, self.b)
        self.assertIsNone(self.ab.engine.session(sid).get("pending_action"))

    def test_replay_uses_only_confirmed_snapshots_and_sends_no_radio(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.aa.engine.legal_action(sid, bytes((0,)))
        pump(self.a, self.b)
        snapshots = self.ab.engine.replay_frames(sid)
        self.assertGreaterEqual(len(snapshots), 2)
        before = (len(self.a.sent), len(self.b.sent))
        self.b.control(tab, "replay")
        pump(self.a, self.b)
        replay = self.ab.tabs.replays[tab]
        self.assertEqual(replay["frames"], snapshots)
        self.assertEqual(replay["index"], 0)
        ops = self.b.paint(tab, width=640, height=560)
        self.assertTrue(any("REPLAY" in op[3] for op in ops if op[0] == "text"))
        self.assertEqual(self.ab.tabs.hitboxes.get(tab), None)
        self.b.pointer(tab, "down", 320, 180)
        pump(self.a, self.b)
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.b.control(tab, "replay-next")
        pump(self.a, self.b)
        self.assertEqual(replay["frames"][replay["index"]]["revision"], 1)
        self.b.control(tab, "replay-prev")
        pump(self.a, self.b)
        self.assertEqual(replay["index"], 0)
        self.b.control(tab, "replay-play")
        pump(self.a, self.b)
        self.assertTrue(replay["playing"])
        self.b.advance(1.0)
        pump(self.a, self.b)
        self.assertEqual(replay["index"], len(snapshots) - 1)
        self.assertFalse(replay["playing"])
        self.assertEqual((len(self.a.sent), len(self.b.sent)), before)
        self.b.control(tab, "replay-exit")
        pump(self.a, self.b)
        self.assertNotIn(tab, self.ab.tabs.replays)
        self.assertEqual(self.ab.engine.session(sid)["revision"], 1)

    def test_replay_cleanup_on_tab_close_and_game_updates(self):
        sid = self._invite()
        self._accept(sid)
        tab = "game:" + sid
        self.aa.engine.legal_action(sid, bytes((0,)))
        pump(self.a, self.b)
        self.b.control(tab, "replay")
        pump(self.a, self.b)
        self.b.control(tab, "replay-play")
        pump(self.a, self.b)
        timer = self.ab.tabs.replays[tab]["timer"]
        self.assertIsNotNone(timer)
        self.b.close_tab(tab)
        pump(self.a, self.b)
        self.assertTrue(timer.cancelled)
        self.assertNotIn(tab, self.ab.tabs.replays)
        self.b.advance(3.0)
        pump(self.a, self.b)
        self.assertEqual(self.b.errors, [])

    def test_cancel_new_game_form_does_not_transmit(self):
        self.a.control("arcade", "actions", "new")
        pump(self.a, self.b)
        self.assertEqual(self.a.asks, [])
        self.a.control("arcade", "invite-game")
        pump(self.a, self.b)
        self.a.cancel_ask()
        pump(self.a, self.b)
        self.assertEqual(self.a.sent, [])
        self.assertEqual(self.aa.engine.sessions(), [])


if __name__ == "__main__":
    unittest.main()
