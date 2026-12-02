"""New public-state card variants, options, and UNO presentation regressions."""
import os
import importlib.util
import subprocess
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from radio_arcade.games.table_games import PokerGame,UnoGame
from radio_arcade.games import poker_holdem as h
from radio_arcade.games import poker_tournament as t
from radio_arcade.games.base import builtin_registry
from radio_arcade.practice import PracticeService
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from tests.test_hosted import Air


class PokerVariantTests(unittest.TestCase):
    def setUp(self):
        self.game=PokerGame()
        self.players=("N0AAA","N0BBB")

    def step(self,s,action=None):
        if action is None:
            action=t.NEXT if s["phase"]=="between" else t.CHECK_CALL
        r=self.game.apply_action(s,self.players,self.players[s["turn"]],bytes([action]))
        encoded=self.game.encode_state(r)
        self.assertEqual(len(encoded),77)
        self.assertEqual(self.game.decode_state(encoded),r)
        self.assertEqual(sum(r["stacks"])+r["pot"],200)
        self.assertEqual(sorted(encoded[25:]),list(range(52)))
        return r

    def test_texas_holdem_and_omaha_five_ten_and_unlimited(self):
        for variant in ("holdem","omaha"):
            for hands in (5,10,0):
                with self.subTest(variant=variant,hands=hands):
                    state=h.initial(self.players,42,hands,variant)
                    self.assertEqual(len(state["hands"][0]),2 if variant=="holdem" else 4)
                    self.assertEqual(state["visible"],0)
                    self.assertEqual(self.game.view_model(state,self.players)["poker"]["board"],[])
                    for i in range(110):
                        if state["finished"]:break
                        state=self.step(state)
                        if state["phase"]=="postbet" and state["street"]==1:
                            self.assertEqual(state["visible"],3)
                            self.assertEqual(len(self.game.view_model(state,self.players)["poker"]["board"]),3)
                    if hands:
                        self.assertTrue(state["finished"])
                        self.assertEqual(state["hand"],hands)
                    else:
                        self.assertFalse(state["finished"])
                        self.assertGreater(state["hand"],hands)

    def test_preflop_twenty_chip_bet_and_fold_does_not_reveal_board(self):
        for variant in ("holdem","omaha"):
            state=h.initial(self.players,2026,5,variant)
            state=self.step(state,t.BET20)
            state=self.step(state,t.FOLD)
            self.assertEqual(state["stacks"],[105,95])
            self.assertEqual(state["last_pot"],30)
            self.assertEqual(state["street"],0)
            self.assertEqual(state["phase"],"between")
            self.assertEqual(state["visible"],0)
            view=self.game.view_model(state,self.players)["poker"]
            self.assertEqual(view["board"],[])
            self.assertEqual(view["street"],"Folded pre-flop")
            self.assertEqual(view["phase_label"],"HAND OVER")
            self.assertEqual(view["hand_result"],"N0AAA wins 30 chips · N0BBB folded")
            self.assertEqual(view["hands"][0]["hand_name"],"No showdown")
            legacy=state.copy();legacy["visible"]=5
            restored=self.game.decode_state(self.game.encode_state(legacy))
            self.assertEqual(restored,legacy)
            old_view=self.game.view_model(restored,self.players)["poker"]
            self.assertEqual(old_view["board"],[])
            self.assertEqual(old_view["board_count"],0)

    def test_flop_and_turn_are_revealed_only_after_betting(self):
        for variant in ("holdem","omaha"):
            for street,revealed in ((1,3),(2,4),(3,5)):
                state=h.initial(self.players,123,5,variant)
                for _ in range(street):
                    state=self.step(state,t.CHECK_CALL)
                    state=self.step(state,t.CHECK_CALL)
                self.assertEqual(state["phase"],"postbet")
                self.assertEqual(state["visible"],revealed)
                self.assertEqual(len(self.game.view_model(state,self.players)["poker"]["board"]),revealed)
                state=self.step(state,t.BET5)
                state=self.step(state,t.FOLD)
                self.assertEqual(state["visible"],revealed)
                view=self.game.view_model(state,self.players)["poker"]
                self.assertEqual(view["board_count"],revealed)
                self.assertTrue(view["street"].startswith("Folded "))
                self.assertIn("folded",view["hand_result"])

    def test_all_in_runout_and_river_showdown_are_fully_revealed(self):
        for variant in ("holdem","omaha"):
            state=h.initial(self.players,991,5,variant)
            state=self.step(state,t.ALL_IN)
            self.assertEqual(state["visible"],0)
            state=self.step(state,t.CHECK_CALL)
            self.assertEqual(state["phase"],"showdown")
            self.assertEqual(state["visible"],5)
            view=self.game.view_model(state,self.players)["poker"]
            self.assertEqual(view["street"],"All-in showdown")
            self.assertEqual(view["phase_label"],"MATCH COMPLETE")
            self.assertEqual(len(view["board"]),5)

            state=h.initial(self.players,76,5,variant)
            for _ in range(4):
                state=self.step(state,t.CHECK_CALL)
                state=self.step(state,t.CHECK_CALL)
            self.assertEqual(state["phase"],"between")
            view=self.game.view_model(state,self.players)["poker"]
            self.assertEqual(view["street"],"Showdown")
            self.assertEqual(len(view["board"]),5)

    def test_omaha_exactly_two_hole_cards(self):
        # A five-heart royal flush on the board works in Hold'em, but is
        # deliberately *not* an Omaha straight flush with only clubs in hand.
        board=[8+2*13,9+2*13,10+2*13,11+2*13,12+2*13]
        holdem=h.best_rank(self.game,[0,1],board,"holdem")
        omaha=h.best_rank(self.game,[0,1,2,3],board,"omaha")
        self.assertEqual(holdem[0],8)
        self.assertNotEqual(omaha[0],8)

    def test_fold_raise_and_all_in_preserve_chips(self):
        for variant in ("holdem","omaha"):
            s=h.initial(self.players,17,0,variant)
            s=self.step(s,t.BET10)
            s=self.step(s,t.CHECK_CALL)
            self.assertEqual(s["street"],1)
            s=self.step(s,t.BET5)
            s=self.step(s,t.FOLD)
            self.assertEqual(s["phase"],"between")
            self.assertEqual(s["stacks"],[115,85])
            s=self.step(s,t.NEXT)
            self.assertEqual(s["hand"],2)
            s=self.step(s,t.ALL_IN)
            s=self.step(s,t.CHECK_CALL)
            self.assertTrue(s["finished"] or s["phase"]=="between")
            self.assertEqual(s["visible"],5)

    def test_persisted_creation_options_and_radio_start_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            air=Air()
            a=ArcadeService("N0AAA",air.station(),SessionStore(Path(directory)/"a.db"))
            b=ArcadeService("N0BBB",air.station(),SessionStore(Path(directory)/"b.db"))
            try:
                for variant in ("holdem","omaha","draw"):
                    sid=a.create_game("poker",peer="N0BBB",
                          options={"variant":variant,"hands":5})
                    air.pump();b.accept_invite(sid);air.pump()
                    if a.session(sid)["status"]=="lobby":
                        a.start_game(sid);air.pump()
                    left,right=a.session(sid),b.session(sid)
                    self.assertEqual(left["state"],right["state"])
                    self.assertEqual(left["game_options"],{"variant":variant,"hands":5})
                    self.assertEqual(len(left["state"]),77)
                    self.assertEqual(left["view"]["poker"].get("variant"),None if variant=="draw" else variant)
                self.assertTrue(all(game.name.endswith("(Beta)") for game in builtin_registry(False).catalog()
                                    if game.game_id in (14,15,16,17,18)))
                self.assertFalse(any(game.name.endswith("(Beta)") for game in builtin_registry(False).catalog()
                                     if game.game_id<=13))
            finally:
                a.close();b.close()

    def test_tournament_two_seat_cap_and_restart_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            db=Path(directory)/"coordinator.db"
            air=Air()
            engine=ArcadeService("N0AAA",air.station(),SessionStore(db))
            try:
                sid=engine.create_game("poker",options={"variant":"omaha","hands":10})
                engine.invite_player(sid,"N0BBB")
                with self.assertRaisesRegex(ValueError,"full"):
                    engine.invite_player(sid,"N0CCC")
            finally:engine.close()
            store=SessionStore(db)
            try:
                saved=next(row for row in store.load_sessions() if row["id"]==sid)
                self.assertEqual(saved["game_options"],{"variant":"omaha","hands":10})
            finally:store.close()

    def test_invalid_variant_options_do_not_create_lobby(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ,{"RADIO_ARCADE_HOME":directory}):
                service=PracticeService("N0AAA")
                try:
                    for options in ({"variant":"stud","hands":5},
                                    {"variant":"holdem","hands":1},
                                    {"variant":"omaha","hands":"5"},
                                    {"variant":"draw","hands":999}):
                        with self.assertRaises(ValueError):
                            service.create_game("poker",options=options)
                    self.assertEqual(service.sessions(),[])
                finally:service.close()

    def test_practice_holdem_and_omaha_complete_tournament(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"RADIO_ARCADE_HOME":directory}):
            service=PracticeService("N0AAA")
            try:
                for variant in ("holdem","omaha"):
                    sid=service.create_game("poker",options={"variant":variant,"hands":5})
                    for step in range(220):
                        row=service.session(sid)
                        if row["status"]=="finished":break
                        self.assertEqual(row["current_player"],"N0AAA")
                        state=self.game.decode_state(row["state"])
                        action=t.NEXT if state["phase"]=="between" else t.CHECK_CALL
                        service.legal_action(sid,bytes([action]))
                    else:raise AssertionError("tournament stalled")
                    self.assertEqual(service.session(sid)["status"],"finished")
                    self.assertEqual(len(service.session(sid)["state"]),77)
            finally:service.close()


class WebCardPresentationTests(unittest.TestCase):
    def test_uno_local_hand_hidden_opponents_wild_selection_and_observer(self):
        source=r"""
(async()=>{
const fs=require('fs');
const source=fs.readFileSync('radio_arcade/web_assets/app.js','utf8');
const start=source.indexOf('function renderUno('),end=source.indexOf('function renderPoker(',start);
if(start<0||end<0)throw Error('UNO function not found');
const segment=source.slice(start,end);
function node(tag,cls='',text=''){
  return {tag,className:cls,textContent:text,children:[],events:{},disabled:false,
    append(...items){this.children.push(...items);return this},
    setAttribute(k,v){this[k]=v},
    addEventListener(k,fn){this.events[k]=fn}
  };
}
const all=obj=>[obj,...obj.children.flatMap(all)];
const state={snapshot:{callsign:'N0AAA'},unoWildChoice:new Map()};
const sent=[];
const fn=new Function('node','state','canAct','renderGame','submitAction',segment+';return renderUno;')(
 node,state,()=>true,()=>{},async action=>{sent.push(action);return true;});
const red={card_id:4,label:'Red 4',face:'4',color:'red',playable:true};
const blue={card_id:44,label:'Blue 5',face:'5',color:'blue',playable:false};
const wild={card_id:52,label:'Wild',face:'WILD',color:'wild',playable:true};
const opponent=[...Array(7)].map((_,i)=>({card_id:17+i,label:'Yellow '+i,face:String(i),color:'yellow',playable:true}));
const data={hands:[{player:'N0AAA',cards:[red,blue,wild],count:3,uno:false},
 {player:'N0BBB',cards:opponent,count:7,uno:false}],top:red,color:'red',
 colors:['red','yellow','green','blue'],direction:1,deck_count:26,phase:'play'};
const session={id:'UNO-A',current_player:'N0AAA',status:'active'};
const view={uno:data,winner:null};
const first=node('main');fn(session,view,first);
const nodes=all(first);
if(nodes.filter(x=>x.className==='uno-card-back').length!==7)throw Error('opponent backs count');
if(nodes.filter(x=>x.className.startsWith('uno-card ')).length!==3)throw Error('own card count');
if(nodes.find(x=>x.className.includes('uno-color-blue')&&x.tag==='button').disabled!==true)throw Error('unplayable card enabled');
const labels=nodes.map(x=>x.textContent).join('|');
if(labels.includes('Yellow 0'))throw Error('opponent card face leaked');
const wildButton=nodes.find(x=>x.tag==='button'&&x.className.includes('uno-color-wild'));
wildButton.events.click();
if(sent.length)throw Error('RF sent on wild selection');
const second=node('main');fn(session,view,second);
const green=all(second).find(x=>x.className==='uno-pick uno-color-green');
if(!green)throw Error('wild color picker missing');
await green.events.click();
if(sent.length!==1||sent[0][0]!==52||sent[0][1]!==2)throw Error('wrong 2-byte wild action');
const third=node('main');fn(session,view,third);
const draw=all(third).find(x=>x.className==='button uno-draw');
await draw.events.click();
if(sent.length!==2||sent[1][0]!==255)throw Error('draw/pass action missing');
state.snapshot.callsign='OBSERVER';
const watch=node('main');fn(session,view,watch);
if(all(watch).some(x=>x.tag==='button'&&x.className.startsWith('uno-card ')))throw Error('observer revealed a hand');
console.log('UNO web presentation actions passed');
})();
"""
        result=subprocess.run(["node","-e",source],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)


@unittest.skipUnless(importlib.util.find_spec("PySide6"),"desktop UI dependencies unavailable")
class DesktopCardPresentationTests(unittest.TestCase):
    def test_uno_local_hand_versus_hidden_opponent_cards(self):
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QPushButton,QLabel
        from radio_arcade.desktop import ArcadeWindow
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        game=UnoGame();players=("N0AAA","N0BBB")
        state=game.new_state(players);view=game.view_model(state,players)
        session=dict(id="UNO-UI",status="active",pending_action=None,resync_pending=False,
                     current_player="N0AAA")
        root=QWidget();layout=QVBoxLayout(root);sent=[]
        stub=SimpleNamespace(board_layout=layout,_submit_action=sent.append,
            settings=SimpleNamespace(callsign="N0AAA",observer_mode=False,
                                     transport="practice",tx_enabled=True))
        ArcadeWindow._render_uno(stub,session,view)
        root.show();app.processEvents()
        faces=root.findChildren(QPushButton,"unoCard")
        backs=root.findChildren(QLabel,"unoBack")
        self.assertEqual(len(faces),7)
        self.assertEqual(len(backs),7)
        self.assertEqual(sum(b.isEnabled() for b in faces),
                         sum(c["playable"] for c in view["uno"]["hands"][0]["cards"]))
        draw=root.findChild(QPushButton,"unoDraw")
        self.assertIsNotNone(draw)
        draw.click()
        self.assertEqual(sent,[bytes([255])])
        root.close()

    def test_holdem_fold_desktop_renders_only_unreached_card_backs(self):
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QLabel
        from radio_arcade.desktop import ArcadeWindow
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        game=PokerGame();players=("N0AAA","N0BBB")
        def render(state):
            root=QWidget();layout=QVBoxLayout(root);sent=[]
            stub=SimpleNamespace(board_layout=layout,_poker_discards={},
                                 _submit_action=sent.append,
                                 settings=SimpleNamespace(callsign="N0AAA",
                                     observer_mode=False,transport="practice",tx_enabled=True))
            session=dict(id="P-FOLD",status="active",pending_action=None,
                         resync_pending=False,current_player=None)
            ArcadeWindow._render_poker(stub,session,game.view_model(state,players))
            root.show();app.processEvents()
            return root
        state=h.initial(players,2026,5,"holdem")
        state=game.apply_action(state,players,players[0],bytes([t.BET20]))
        state=game.apply_action(state,players,players[1],bytes([t.FOLD]))
        root=render(state)
        cards=root.findChildren(QLabel,"pokerCommunityCard")
        self.assertEqual([card.text() for card in cards],["◆"]*5)
        labels=[label.text().upper() for label in root.findChildren(QLabel)]
        self.assertTrue(any("FOLDED PRE-FLOP" in label for label in labels))
        self.assertTrue(any("HAND OVER" in label for label in labels))
        root.close()
        state=h.initial(players,2026,5,"holdem")
        state=game.apply_action(state,players,players[0],bytes([t.CHECK_CALL]))
        state=game.apply_action(state,players,players[1],bytes([t.CHECK_CALL]))
        root=render(state)
        cards=root.findChildren(QLabel,"pokerCommunityCard")
        self.assertEqual(len(cards),5)
        self.assertEqual(sum(card.text()=="◆" for card in cards),2)
        root.close()

    def test_poker_variant_creation_dialog_and_holdem_board(self):
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QLabel
        from radio_arcade.desktop import ArcadeWindow,CreateTableDialog
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        info=next(g for g in builtin_registry(False).catalog() if g.key=="poker")
        dialog=CreateTableDialog(info,SimpleNamespace(transport="practice",callsign="N0AAA"))
        self.assertEqual(dialog.options,{"variant":"draw","hands":5})
        dialog.poker_variant.setCurrentIndex(1)
        self.assertEqual(dialog.options["variant"],"holdem")
        dialog.close()
        game=PokerGame();state=h.initial(("N0AAA","N0BBB"),123,5,"holdem")
        view=game.view_model(state,("N0AAA","N0BBB"))
        root=QWidget();layout=QVBoxLayout(root);sent=[]
        stub=SimpleNamespace(board_layout=layout,_poker_discards={},_submit_action=sent.append,
            settings=SimpleNamespace(callsign="N0AAA",observer_mode=False,
                                     transport="practice",tx_enabled=True))
        session=dict(id="POKER-UI",status="active",pending_action=None,resync_pending=False,
                     current_player="N0AAA")
        ArcadeWindow._render_poker(stub,session,view)
        root.show();app.processEvents()
        self.assertTrue(any("TEXAS HOLD" in label.text() for label in root.findChildren(QLabel)))
        self.assertEqual(len(root.findChildren(QLabel,"pokerBack")),2)
        root.close()


class UnoPrivateHandTests(unittest.TestCase):
    def setUp(self):
        self.game=UnoGame()
        self.players=("N0AAA","N0BBB","N0CCC")

    def test_structured_view_hides_all_hands_in_shared_text(self):
        state=self.game.new_state(self.players)
        view=self.game.view_model(state,self.players)
        self.assertEqual(len(view["uno"]["hands"]),3)
        self.assertNotIn(self.players[1]+":", "\n".join(view["lines"]))
        self.assertNotIn(self.players[2]+":", "\n".join(view["lines"]))
        wire=self.game.encode_state(state)
        self.assertEqual(self.game.decode_state(wire),state)
        for hand,record in zip(state["hands"],view["uno"]["hands"]):
            self.assertEqual([card["card_id"] for card in record["cards"]],hand)

    def test_four_station_hosted_uno_public_state_and_turns(self):
        with tempfile.TemporaryDirectory() as directory:
            air=Air()
            engines=[ArcadeService("N0"+str(i)+"AA",air.station(),
                                    SessionStore(Path(directory)/(str(i)+".db")))
                     for i in range(4)]
            try:
                host=engines[0]
                sid=host.create_game("uno",hosted=True)
                air.pump()
                for guest in engines[1:]:
                    guest.join_game(sid)
                    air.pump()
                host.start_game(sid)
                air.pump()
                raw=host.session(sid)["state"]
                self.assertEqual(len(raw),66)
                self.assertTrue(all(engine.session(sid)["state"]==raw for engine in engines))
                host.legal_action(sid,bytes([255]))
                air.pump()
                raw=host.session(sid)["state"]
                self.assertTrue(all(engine.session(sid)["state"]==raw for engine in engines))
                self.assertEqual(self.game.decode_state(raw)["turn"],1)
            finally:
                for engine in engines:engine.close()

    def test_legal_play_wild_color_and_draw_pass(self):
        state=self.game.new_state(self.players)
        # A wild card is always legal; no special encrypted payload.
        wild=52
        player=state["turn"]
        if wild not in state["hands"][player]:
            # Swap, do not drop a card: preserve the public 56-card inventory.
            other=next(group for group in [*state["hands"],state["deck"],state["discard"]]
                       if wild in group)
            index=other.index(wild)
            other[index],state["hands"][player][0]=state["hands"][player][0],other[index]
        result=self.game.apply_action(state,self.players,self.players[player],bytes([wild,2]))
        self.assertEqual(result["color"],2)
        self.assertEqual(result["discard"][-1],wild)
        self.assertEqual(self.game.decode_state(self.game.encode_state(result)),result)
        drawn=self.game.apply_action(state,self.players,self.players[player],bytes([255]))
        self.assertEqual(drawn["turn"],1)
        self.assertEqual(len(drawn["hands"][player]),len(state["hands"][player])+1)

    def test_practice_uno_auto_plays_computer(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{"RADIO_ARCADE_HOME":directory}):
            service=PracticeService("N0AAA")
            try:
                sid=service.create_game("uno")
                for step in range(300):
                    row=service.session(sid)
                    if row["status"]=="finished":break
                    self.assertEqual(row["current_player"],"N0AAA")
                    seat=next(h for h in row["view"]["uno"]["hands"] if h["player"]=="N0AAA")
                    options=[card for card in seat["cards"] if card["playable"]]
                    action=(bytes([255]) if not options else
                            bytes([options[0]["card_id"],0]) if options[0]["color"]=="wild" else
                            bytes([options[0]["card_id"]]))
                    service.legal_action(sid,action)
                else:raise AssertionError("UNO practice match stalled")
                self.assertEqual(service.session(sid)["status"],"finished")
            finally:service.close()


if __name__=="__main__":
    unittest.main()
