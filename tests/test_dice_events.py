"""Common game-neutral dice record; deterministic Conquest rolls, zero RF cost."""
import tempfile
import unittest
from pathlib import Path

from radio_arcade.dice_events import _normalise,describe_dice,recent_dice_events,MAX_ROUNDS
from radio_arcade.games.world_conquest import WorldConquestGame,ROLL_ONCE
from radio_arcade.games.world_geo import TERRITORIES
from radio_arcade.service import ArcadeService
from radio_arcade.store import SessionStore
from radio_arcade.wire import Kind,decode_action
from tests.test_hosted import Air


class DiceRecordTests(unittest.TestCase):
    def setUp(self):
        self.game=WorldConquestGame()
        self.players=('AG7SU','K7ABC')

    def battle(self, *, classic=False, all_rounds=False, attackers=16, defenders=12):
        g=self.game
        original=g.initial_from_rng(self.players,140102,rules='classic' if classic else 'quick')
        a=next(i for i in range(42) if original['owner'][i]==0 and
               any(original['owner'][j]!=0 for j in TERRITORIES[i].adjacent))
        d=next(j for j in TERRITORIES[a].adjacent if original['owner'][j]!=0)
        original['phase']='attack';original['remaining']=0
        original['armies'][a]=attackers;original['armies'][d]=defenders
        action=bytes((0x20 if all_rounds else ROLL_ONCE,a,d,3,0))
        after=g.apply_action(original,self.players,self.players[0],action)
        events=recent_dice_events(g,self.players,
            [{'revision':1,'actor':self.players[0],'body':action}],
            {0:g.encode_state(original),1:g.encode_state(after)})
        return original,after,action,events

    def test_single_round_shows_exact_dice_comparisons_and_losses(self):
        for classic in (False,True):
            with self.subTest(classic=classic):
                before,after,action,events=self.battle(classic=classic)
                self.assertEqual(len(events),1)
                item=events[0]
                self.assertEqual(item['total_rounds'],1)
                round_=item['rounds'][0]
                attack,defense=round_['groups']
                self.assertEqual((attack['sides'],defense['sides']),(6,6))
                self.assertEqual(len(attack['values']),3)
                self.assertEqual(len(defense['values']),2)
                self.assertEqual(attack['values'],sorted(attack['values'],reverse=True))
                self.assertEqual(defense['values'],sorted(defense['values'],reverse=True))
                self.assertEqual(len(round_['comparisons']),2)
                for cmp in round_['comparisons']:
                    self.assertEqual(cmp['winner'],'attacker' if cmp['left']>cmp['right'] else 'defender')
                losses=round_['losses']
                a,d=action[1:3]
                self.assertEqual(losses['attacker']+losses['defender'],2)
                self.assertEqual(before['armies'][a]-after['armies'][a],losses['attacker'])
                self.assertEqual(before['armies'][d]-after['armies'][d],losses['defender'])
                self.assertIn('Attacker:',describe_dice(item))
                self.assertIn('Defender:',describe_dice(item))
                self.assertEqual(item,self.game.dice_events(before,after,self.players,
                    self.players[0],action) | {'revision':1,'actor':'AG7SU','game':'world-conquest'})

    def test_full_battle_keeps_last_ten_rounds_and_correct_total(self):
        before,after,action,events=self.battle(all_rounds=True,attackers=70,defenders=55)
        item=events[0]
        self.assertGreater(item['total_rounds'],MAX_ROUNDS)
        self.assertEqual(len(item['rounds']),MAX_ROUNDS)
        self.assertIn('earlier rolls',describe_dice(item))
        a,d=action[1:3]
        self.assertEqual(int(item['summary'].split(' total armies lost')[0].split(' · ')[-1]),
                         before['armies'][a]+before['armies'][d]-after['armies'][a]-after['armies'][d])
        self.assertEqual(self.game.encode_state(self.game.apply_action(before,self.players,
            self.players[0],action)),self.game.encode_state(after))

    def test_no_guessing_across_snapshot_gaps_or_mismatched_state(self):
        before,after,action,events=self.battle()
        g=self.game
        move={'revision':3,'actor':self.players[0],'body':action}
        self.assertEqual(recent_dice_events(g,self.players,[move],
                       {3:g.encode_state(after)}),[])
        different=g.decode_state(g.encode_state(after))
        different['armies'][action[1]]+=1
        self.assertEqual(recent_dice_events(g,self.players,[move],
            {2:g.encode_state(before),3:g.encode_state(different)}),[])
        self.assertEqual(recent_dice_events(g,self.players,
            [{**move,'body':b'\x30'}],{2:g.encode_state(before),3:g.encode_state(after)}),[])

    def test_generic_game_contract_and_bad_dice_are_rejected(self):
        class DiceGame:
            key='future-dice-game'
            @staticmethod
            def decode_state(payload):return int.from_bytes(payload,'big')
            @staticmethod
            def dice_events(before,after,players,actor,action):
                if action!=b'\x01':return None
                return {'title':'Skill check','summary':'Success', 'total_rounds':1,
                        'rounds':[{'groups':[{'label':'Player','sides':20,'values':[13]}],
                                   'losses':{'attacker':0,'defender':0}}]}
        event=recent_dice_events(DiceGame(),('AG7SU',),
            [{'revision':1,'actor':'AG7SU','body':b'\x01'}],{0:b'\x00',1:b'\x01'})
        self.assertEqual(event[0]['rounds'][0]['groups'][0]['sides'],20)
        self.assertIn('13',describe_dice(event[0]))
        with self.assertRaisesRegex(ValueError,'outside its range'):
            _normalise({'total_rounds':1,'rounds':[{'groups':[{'label':'Cheat',
                        'sides':6,'values':[7]}]}]},1,'AG7SU','bad')

    def test_common_qt_dice_widget_has_visible_roll_and_history(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget
        from radio_arcade.desktop import ArcadeWindow
        app=QApplication.instance() or QApplication([])
        before,after,action,events=self.battle()
        parent=QWidget()
        widget=ArcadeWindow._dice_results_widget(parent,{"dice_history":events})
        self.assertEqual(widget.objectName(),"diceResultsPanel")
        visible=' '.join(label.text() for label in widget.findChildren(QLabel))
        self.assertIn('LAST CONFIRMED DICE',visible)
        self.assertIn('AG7SU',visible)
        self.assertIn('Attacker:',visible)
        self.assertIn('Defender:',visible)
        self.assertIn('total armies lost',visible)
        self.assertFalse(widget.findChildren(QPushButton))
        # A full battle with >10 rolls must offer an inspectable history.
        _,_,_,full=self.battle(all_rounds=True,attackers=70,defenders=55)
        more=ArcadeWindow._dice_results_widget(parent,{"dice_history":full})
        self.assertEqual(more.findChild(QPushButton,"diceHistoryButton").text(),
                         "⚄  View all dice rolls")
        parent.close()
        widget.deleteLater();more.deleteLater();app.processEvents()

    def test_two_stations_identical_roll_audit_without_new_packets(self):
        with tempfile.TemporaryDirectory() as tmp:
            air=Air()
            nodes=[ArcadeService(name,air.station(),SessionStore(Path(tmp)/f'{name}.db'))
                   for name in self.players]
            host,guest=nodes
            try:
                sid=host.create_game('world-conquest',self.players[1])
                air.pump();guest.accept_invite(sid);air.pump()
                if host.session(sid)['status']=='lobby':
                    host.start_game(sid);air.pump()
                state=self.game.decode_state(host.session(sid)['state'])
                a=next(i for i in range(42) if state['owner'][i]==0 and
                       any(state['owner'][j]!=0 for j in TERRITORIES[i].adjacent))
                d=next(j for j in TERRITORIES[a].adjacent if state['owner'][j]!=0)
                host.legal_action(sid,bytes((0x10,a)));air.pump()
                before_revision=host.session(sid)['revision']
                before_frames=len(air.frames)
                host.legal_action(sid,bytes((ROLL_ONCE,a,d,3,0)));air.pump()
                self.assertEqual(host.session(sid)['revision'],before_revision+1)
                a_view=host.session(sid)
                b_view=guest.session(sid)
                self.assertEqual(a_view['state'],b_view['state'])
                self.assertEqual(a_view['last_dice'],b_view['last_dice'])
                self.assertEqual(a_view['dice_history'],b_view['dice_history'])
                self.assertEqual(a_view['last_dice']['revision'],before_revision+1)
                self.assertEqual(a_view['last_dice']['actor'],'AG7SU')
                self.assertTrue(air.frames[before_frames:])
                self.assertTrue(all(packet.kind in (Kind.COMMIT,Kind.ACK)
                                    for packet in air.frames[before_frames:]))
                before_reads=len(air.frames)
                for _ in range(4):
                    host.session(sid);guest.session(sid)
                self.assertEqual(len(air.frames),before_reads)  # read-only UI
            finally:
                for node in nodes:node.close()


if __name__=='__main__':unittest.main()
