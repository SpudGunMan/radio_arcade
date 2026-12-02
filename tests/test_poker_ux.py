"""Poker's UI hides opponents locally while its radio state stays explicit."""
import importlib.util
import os
import subprocess
import unittest

from radio_arcade.games.table_games import PokerGame


class PokerPresentationTests(unittest.TestCase):
    def setUp(self):
        self.game = PokerGame()
        self.players = ("AG7SU", "K7ABC")
        self.state = self.game.new_state(self.players)
        self.view = self.game.view_model(self.state, self.players)

    def test_tens_use_full_rank_in_all_suits(self):
        tens=[8+13*i for i in range(4)]
        self.assertEqual([self.game.label(c) for c in tens], ["10♣", "10♦", "10♥", "10♠"])
        state=self.game.new_state(self.players)
        deck=tens+[c for c in range(52) if c not in tens]
        state["hands"]=[deck[:5],deck[5:10]]
        state["deck"]=deck[10:]
        wire=self.game.encode_state(state)
        cards=self.game.view_model(state,self.players)["poker"]["hands"][0]["cards"][:4]
        self.assertEqual([c["value"] for c in cards], ["10"]*4)
        self.assertEqual([c["suit"] for c in cards], list("♣♦♥♠"))
        self.assertEqual([c["color"] for c in cards], ["black","red","red","black"])
        self.assertEqual([c["card_id"] for c in cards], tens)
        self.assertEqual(wire[3:7], bytes(tens))
        self.assertEqual(self.game.encode_state(state),wire)

    def test_full_card_values_remain_plain_in_wire_state_and_structured_view(self):
        payload = self.game.encode_state(self.state)
        self.assertEqual(len(payload), 55)
        # The established v1 layout is unchanged: n, turn, discard count,
        # then each player's five card IDs as ordinary one-byte values.
        expected = bytes(card for hand in self.state["hands"] for card in hand)
        self.assertEqual(payload[3:13], expected)
        self.assertEqual(self.game.decode_state(payload)["hands"], self.state["hands"])

        hands = self.view["poker"]["hands"]
        self.assertEqual([h["player"] for h in hands], list(self.players))
        for player, cards in zip(self.players, self.state["hands"]):
            self.assertEqual([c["card_id"] for c in next(h for h in hands if h["player"] == player)["cards"]], cards)
        # Shared prose is safe to display; full values remain in the
        # structured game state and the plain protocol payload above.
        lines = "\n".join(self.view["lines"])
        for hand in self.state["hands"]:
            for card in hand:
                self.assertNotIn(self.game.label(card), lines)
        self.assertEqual(self.view["poker"]["phase"], "draw")
        self.assertEqual(self.view["poker"]["deck_count"], 42)
        self.assertEqual(self.view["poker"]["hands"][0]["hand_name"],self.game.hand_name(self.state["hands"][0]))
        from radio_arcade.games.base import builtin_registry
        info=next(game for game in builtin_registry(False).catalog() if game.key=="poker")
        self.assertIn("tui",info.clients)

    def test_practice_ai_completes_its_draw_and_reaches_showdown(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as directory, patch.dict(
                os.environ,{"RADIO_ARCADE_HOME":directory}):
            from radio_arcade.practice import PracticeService
            service=PracticeService("N0CALL")
            try:
                sid=service.create_game("poker")
                self.assertEqual(service.session(sid)["current_player"],"N0CALL")
                service.legal_action(sid,bytes((0,)))  # human stands pat
                result=service.session(sid)
                self.assertEqual(result["status"],"finished")
                self.assertEqual(result["revision"],2)
                self.assertEqual(result["view"]["poker"]["phase"],"showdown")
                self.assertEqual(len(result["state"]),55)
            finally:
                service.close()

    def test_discard_mask_and_draw_protocol_are_unchanged(self):
        action = bytes((0b00101,))
        self.assertEqual(self.game.describe_action(action), "replace 1, 3")
        updated = self.game.apply_action(self.state, self.players, "AG7SU", action)
        self.assertEqual(updated["turn"], 1)
        self.assertEqual(updated["hands"][1], self.state["hands"][1])
        self.assertNotEqual(updated["hands"][0], self.state["hands"][0])
        encoded = self.game.encode_state(updated)
        self.assertEqual(len(encoded), 55)
        self.assertEqual(self.game.decode_state(encoded)["hands"], updated["hands"])

    def test_web_renderer_draws_local_faces_and_opponent_backs(self):
        script = r"""
(async()=>{
const fs=require('fs');
const source=fs.readFileSync('radio_arcade/web_assets/app.js','utf8');
const start=source.indexOf('function renderPoker(');
const end=source.indexOf('\nfunction renderGame(session)',start);
if(start<0||end<0)throw Error('renderPoker not found');
const fragment=source.slice(start,end);
function node(tag,cls='',text=''){
  return {tag,className:cls,textContent:text,children:[],style:{},events:{},disabled:false,
    append(...items){this.children.push(...items);return this},
    setAttribute(k,v){this[k]=v},
    addEventListener(k,fn){this.events[k]=fn}
  };
}
const state={snapshot:{callsign:'AG7SU'},pokerDiscards:new Map()};
let sent=[];
const renderPoker=new Function('node','state','canAct','notify','renderGame','submitAction',
  fragment+';return renderPoker;')(
  node,state,()=>true,()=>{},()=>{},async bytes=>{sent.push(bytes);return {ok:true};});
const cardsA=[{value:'A',suit:'♠',color:'black',card_id:12},
 {value:'K',suit:'♥',color:'red',card_id:24},
 {value:'Q',suit:'♦',color:'red',card_id:37},
 {value:'J',suit:'♣',color:'black',card_id:9},
 {value:'2',suit:'♠',color:'black',card_id:0}];
const cardsB=[{value:'3',suit:'♣',color:'black',card_id:1},
 {value:'4',suit:'♦',color:'red',card_id:15},
 {value:'5',suit:'♥',color:'red',card_id:29},
 {value:'6',suit:'♠',color:'black',card_id:43},
 {value:'7',suit:'♣',color:'black',card_id:5}];
const view={winner:null,poker:{hands:[{player:'AG7SU',cards:cardsA,count:5,hand_name:'One pair'},
  {player:'K7ABC',cards:cardsB,count:5,hand_name:'High card'}],deck_count:42,phase:'draw',turn_index:0}};
const session={id:'poker-test',current_player:'AG7SU',status:'active',game_id:16};
const block=node('div');
renderPoker(session,view,block);
const all=o=>[o,...o.children.flatMap(all)];
let tree=all(block);
const own=tree.filter(x=>x.className.startsWith('poker-card')&&!x.className.includes('poker-card-back')&&x.tag==='button');
const backs=tree.filter(x=>x.className==='poker-card-back');
if(own.length!==5||backs.length!==5)throw Error('wrong face/back card count');
const visible=tree.map(x=>x.textContent||'').join('|');
for(const c of cardsA)if(!visible.includes(c.value)||!visible.includes(c.suit))throw Error('own hand not visible');
for(const c of cardsB)if(visible.includes(c.value+c.suit))throw Error('opponent card face leaked');
own[0].events.click();own[1].events.click();
const nextBlock=node('div');renderPoker(session,view,nextBlock);
tree=all(nextBlock);
const draw=tree.find(x=>x.className==='button poker-draw');
if(!draw||draw.disabled||draw.textContent!=='Draw 2 cards ↗')throw Error('discard selection UI failed');
await draw.events.click();
if(sent.length!==1||sent[0][0]!==3)throw Error('discard mask not submitted as plain action byte');

view.poker.phase="prebet";
Object.assign(view.poker,{hand:1,limit:5,match_status:"Hand 1 / 5 · Pot 10 chips",
  stack_status:"AG7SU: 95 chips · K7ABC: 95 chips",
  controls:[{label:"Check",action:[48]},{label:"Bet 10",action:[51]}]});
const tour=node('div');renderPoker(session,view,tour);
const tourNodes=all(tour);
const bet=tourNodes.find(x=>x.tag==='button'&&x.textContent==='Bet 10');
if(!bet||bet.disabled)throw Error('bet control missing');
if(tourNodes.some(x=>x.tag==='button'&&x.textContent==='Stand pat ✓'))throw Error('draw controls shown during betting');
await bet.events.click();
if(sent.length!==2||sent[1][0]!==51)throw Error('bet not sent as one-byte action');
console.log('web poker local-hand test passed');
})();
"""
        result=subprocess.run(["node", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode,0,result.stderr)


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "install the desktop extra")
class PokerDesktopTests(unittest.TestCase):
    def test_desktop_only_faces_local_hand_and_submits_discard_mask(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QPushButton, QLabel
        from radio_arcade.desktop import ArcadeWindow
        app=QApplication.instance() or QApplication([])
        game=PokerGame();players=("AG7SU","K7ABC")
        state=game.new_state(players);view=game.view_model(state,players)
        root=QWidget();layout=QVBoxLayout(root);sent=[]
        stub=SimpleNamespace(
            settings=SimpleNamespace(callsign="AG7SU",observer_mode=False,transport="practice",tx_enabled=True),
            board_layout=layout,_poker_discards={},
            _submit_action=lambda action:sent.append(action))
        session=dict(id="poker-desktop",players=list(players),status="active",
                     current_player="AG7SU",pending_action=None,resync_pending=False)
        ArcadeWindow._render_poker(stub,session,view)
        root.show();app.processEvents()
        faces=root.findChildren(QPushButton,"pokerCard")
        backs=root.findChildren(QLabel,"pokerBack")
        self.assertEqual(len(faces),5)
        self.assertEqual(len(backs),5)
        visible="|".join([b.text() for b in faces]+[b.text() for b in backs]+
                         [x.text() for x in root.findChildren(QLabel)])
        opponent=next(h for h in view["poker"]["hands"] if h["player"]=="K7ABC")
        for card in opponent["cards"]:
            self.assertNotIn(card["value"]+card["suit"],visible)
        faces[0].setChecked(True);faces[2].setChecked(True);app.processEvents()
        draw=root.findChild(QPushButton,"pokerPrimary")
        self.assertTrue(draw.isEnabled())
        draw.click();app.processEvents()
        self.assertEqual(sent,[bytes((0b00101,))])
        root.close()

    def test_desktop_tournament_setup_and_bet_buttons(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from types import SimpleNamespace
        from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QPushButton,QLabel
        from radio_arcade.desktop import ArcadeWindow
        app=QApplication.instance() or QApplication([])
        game=PokerGame();players=("AG7SU","K7ABC")
        state=game.new_state(players)
        session=dict(id="poker-match",players=list(players),status="active",
                     current_player="AG7SU",pending_action=None,resync_pending=False)
        def render(state):
            root=QWidget();layout=QVBoxLayout(root);sent=[]
            stub=SimpleNamespace(settings=SimpleNamespace(callsign="AG7SU",observer_mode=False,transport="practice",tx_enabled=True),
                                 board_layout=layout,_poker_discards={},_submit_action=sent.append)
            ArcadeWindow._render_poker(stub,session,game.view_model(state,players))
            root.show();app.processEvents()
            return root,sent
        root,sent=render(state)
        next(b for b in root.findChildren(QPushButton) if b.text()=="5 hands").click()
        self.assertEqual(sent,[bytes([32])]);root.close()
        state=game.apply_action(state,players,players[0],sent[0])
        root,sent=render(state)
        self.assertTrue(any("95 chips" in x.text() for x in root.findChildren(QLabel)))
        next(b for b in root.findChildren(QPushButton) if b.text()=="Bet 10").click()
        self.assertEqual(sent,[bytes([51])]);root.close()


if __name__ == "__main__":
    unittest.main()
