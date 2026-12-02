"""Browser-level mobile UX and board-first controls (local, no RF)."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('QTWEBENGINE_DISABLE_SANDBOX','1')
try:
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtWidgets import QApplication
    from PySide6.QtWebEngineWidgets import QWebEngineView
    HAS_WEB_ENGINE=True
except ImportError:
    HAS_WEB_ENGINE=False


@unittest.skipUnless(HAS_WEB_ENGINE,'requires PySide6 WebEngine')
class BrowserResponsiveness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController, make_server
        self.tmp=tempfile.TemporaryDirectory()
        self.home=patch.dict(os.environ,{'RADIO_ARCADE_HOME':self.tmp.name})
        self.home.start()
        self.controller=WebController(Settings(callsign='AG7SU',transport='practice'),
                                      settings_path=str(Path(self.tmp.name)/'settings.json'))
        self.server=make_server(self.controller,port=0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.browser=QWebEngineView()
        self.browser.resize(390,800)
        self.browser.show()

    def tearDown(self):
        self.browser.close()
        self.server.shutdown();self.server.server_close()
        self.thread.join(timeout=3)
        self.controller.close()
        self.home.stop();self.tmp.cleanup()
        self.app.processEvents()

    def js(self, script, wait_ms=10000):
        finished=QEventLoop();got=[]
        timeout=QTimer();timeout.setSingleShot(True);timeout.timeout.connect(finished.quit)
        timeout.start(wait_ms)
        self.browser.page().runJavaScript(script,lambda value:(got.append(value),finished.quit()))
        finished.exec()
        self.assertTrue(got,'JavaScript did not complete')
        return got[0]

    def pause(self,ms=120):
        loop=QEventLoop();QTimer.singleShot(ms,loop.quit);loop.exec()

    def start(self):
        finished=QEventLoop();got=[]
        timer=QTimer();timer.setSingleShot(True);timer.timeout.connect(finished.quit);timer.start(14000)
        def loaded(ok):got.append(ok);finished.quit()
        self.browser.loadFinished.connect(loaded)
        self.browser.setUrl(QUrl(f'http://127.0.0.1:{self.server.server_port}/'))
        finished.exec();self.browser.loadFinished.disconnect(loaded)
        self.assertEqual(got,[True])
        for _ in range(100):
            if self.js("document.querySelector('#connection-status')?.textContent.includes('Local practice')"):
                return
            self.pause(60)
        self.fail('practice UI did not initialize')

    def metrics(self):
        return json.loads(self.js('''JSON.stringify((()=>{
          const ids=['connection-status','global-tx','leaderboard-open','activity-open','settings-open'];
          return {viewport:innerWidth,pageWidth:document.documentElement.scrollWidth,
            items:ids.map(id=>{const el=document.getElementById(id),r=el.getBoundingClientRect();
              return {id,visible:r.width>0&&r.height>0,left:r.left,right:r.right,top:r.top};})};
        })())'''))

    def test_common_dice_results_show_numbers_and_recent_rolls_without_rf(self):
        self.start()
        # A game-neutral dice record can be a 2d6 battle or a future d20.
        result=json.loads(self.js("""(() => {try {
          const a={revision:4,actor:'AG7SU',game:'world-conquest',title:'Alaska → Alberta',
            total_rounds:2,summary:'Captured! · 3 total armies lost',
            rounds:[{groups:[{label:'Attacker',sides:6,values:[6,4,3]},
              {label:'Defender',sides:6,values:[5,2]}],
              comparisons:[{left:6,right:5,winner:'attacker'},
                {left:4,right:2,winner:'attacker'}],
              losses:{attacker:0,defender:2}},
             {groups:[{label:'Attacker',sides:6,values:[1,1]},
              {label:'Defender',sides:6,values:[6]}],
              comparisons:[{left:1,right:6,winner:'defender'}],
              losses:{attacker:1,defender:0}}]};
          const b={revision:2,actor:'N0AAA',game:'future-dice-game',title:'Skill check',
             total_rounds:1,summary:'Success',rounds:[{groups:[{label:'Player',sides:20,values:[13]}],
              comparisons:[],losses:{attacker:0,defender:0}}]};
          const panel=renderDiceHistory({dice_history:[a,b]});
          document.body.append(panel);
          const result={last:panel.querySelector('.dice-results-heading')?.textContent,
            pool:[...panel.querySelectorAll('.dice-face')].map(x=>x.textContent),
            older:panel.querySelector('.dice-more')!==null,
            comparisons:panel.querySelector('.dice-comparison')?.textContent,
            size:panel.getBoundingClientRect().width,
            total:panel.querySelectorAll('.dice-event-title').length};
          panel.remove();return JSON.stringify(result);
        }catch(e){return JSON.stringify({error:String(e)})}})()"""))
        self.assertIsInstance(result,dict,repr(result))
        self.assertIn('AG7SU',result['last'])
        self.assertEqual(result['pool'][:3],['1','1','6'])  # newest round first
        self.assertIn('1 ≤ 6',result['comparisons'])
        self.assertTrue(result['older'])
        self.assertEqual(result['total'],3)  # latest, older rounds, prior roll
        self.assertGreater(result['size'],200)
        self.assertTrue(self.js('renderDiceHistory({dice_history:[]})===null'))

    def test_solo_scorecards_show_own_and_heard_callsigns_on_phone(self):
        own={'player':'AG7SU','score':650,'source':'witnessed','metrics':{'solo':True}}
        heard={'player':'N0AAA','score':850,'source':'gossip','metrics':{}}
        self.start()
        from json import dumps
        row={'game_id':19,'player':'AG7SU','personal_best':own,
             'heard_best':heard,'points_to_beat':201}
        for width in (320,360,390,700):
            with self.subTest(width=width):
                self.browser.resize(width,800)
                self.pause(140)
                self.js('renderLeaderboard([], '+dumps([row])+');true')
                result=json.loads(self.js("""JSON.stringify((()=>{
                  const root=document.querySelector('#leaderboard-body');
                  const card=root.querySelector('.solo-challenge');
                  const own=card?.querySelector('.solo-own');
                  const heard=card?.querySelector('.solo-heard');
                  const headings=[...root.querySelectorAll('.solo-score-heading')].map(x=>x.textContent);
                  return {own:own?.textContent,heard:heard?.textContent,
                    target:card?.querySelector('.solo-challenge-target')?.textContent,
                    cards:root.querySelectorAll('.solo-challenge').length,
                    overflow:root.scrollWidth>root.clientWidth+1,headings};
                })())"""))
                self.assertEqual(result['cards'],1)
                self.assertIn('AG7SU',result['own'])
                self.assertIn('650',result['own'])
                self.assertIn('N0AAA',result['heard'])
                self.assertIn('850',result['heard'])
                self.assertIn('unverified',result['heard'])
                self.assertIn('201',result['target'])
                self.assertFalse(result['overflow'],result)
        self.js('renderLeaderboard([], [{game_id:19,player:"AG7SU",personal_best:null,heard_best:null}]);true')
        self.assertTrue(self.js("document.querySelector('.solo-own').textContent.includes('AG7SU')"))

    def test_phone_toolbar_has_no_offscreen_buttons_and_dialogs_work(self):
        self.controller.engine.store.record_arcade_result("TEST-SCORE",1,{"AG7SU":1200})
        self.start()
        for width in (320,360,390,520,768):
            with self.subTest(width=width):
                self.browser.resize(width,800);self.pause(130)
                m=self.metrics()
                self.assertLessEqual(m['pageWidth'],m['viewport']+1,m)
                for item in m['items']:
                    self.assertTrue(item['visible'],item)
                    self.assertGreaterEqual(item['left'],-0.5,item)
                    self.assertLessEqual(item['right'],m['viewport']+0.5,item)
        self.browser.resize(390,800);self.pause()
        self.js("document.querySelector('#leaderboard-open').click();true")
        self.assertTrue(self.js("document.querySelector('#leaderboard-dialog').open"))
        leaderboard=json.loads(self.js("""JSON.stringify((()=>{
          const root=document.querySelector('#leaderboard-body');
          const rows=[...root.querySelectorAll('.leaderboard-row')];
          const dialog=document.querySelector('#leaderboard-dialog').getBoundingClientRect();
          return {count:rows.length,overflow:root.scrollWidth>root.clientWidth+1,
                  fit:rows.every(el=>{const r=el.getBoundingClientRect();
                    return r.left>=dialog.left-2&&r.right<=dialog.right+2;})};
        })())"""))
        self.assertEqual(leaderboard['count'],1)
        self.assertFalse(leaderboard['overflow'])
        self.assertTrue(leaderboard['fit'])
        self.js("document.querySelector('#leaderboard-dialog').close();true")
        self.js("document.querySelector('#settings-open').click();true")
        self.assertTrue(self.js("document.querySelector('#settings-dialog').open"))
        self.js("document.querySelector('#settings-dialog').close();true")
        self.js("document.querySelector('#activity-open').click();true")
        self.assertTrue(self.js("document.querySelector('#activity-open').getAttribute('aria-expanded')==='true'"))
        self.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));true")
        self.assertTrue(self.js("document.querySelector('#activity-inbox').hidden"))

    def test_first_time_player_can_create_table_and_play_a_turn(self):
        self.start()
        self.assertTrue(self.js("!!document.querySelector('.game-library')"))
        self.js("""(()=>{
          const card=[...document.querySelectorAll('.game-library-card')]
            .find(el=>el.textContent.toLowerCase().includes('tic-tac-toe'));
          if(!card)throw Error('Tic-Tac-Toe library card missing');
          card.querySelector('button.primary').click();
          return true;
        })()""")
        for _ in range(80):
            if self.js("document.querySelectorAll('.board-tictactoe .ttt-cell').length===9"):
                break
            self.pause(80)
        self.assertTrue(self.js("document.querySelectorAll('.board-tictactoe .ttt-cell').length===9"))
        self.assertTrue(self.js("!!state.session && state.session.status==='active'"))
        # A periodic server update must not kick an operator out of the menu.
        self.js("document.querySelector('#session-actions .table-action-menu').open=true;renderSessionActions(state.session);true")
        self.assertTrue(self.js("document.querySelector('#session-actions .table-action-menu').open"))
        self.assertTrue(self.js("!state.snapshot?.transmitting"))
        self.js("document.querySelector('.board-tictactoe .ttt-cell:enabled').click();true")
        for _ in range(80):
            if self.js("Number(state.session?.revision||0)>0"):
                break
            self.pause(80)
        self.assertTrue(self.js("Number(state.session?.revision||0)>0"))

    def test_dots_board_is_just_16_dots_and_24_gray_lines_then_colored(self):
        self.controller.engine.create_game("dots-and-boxes")
        self.start()
        for _ in range(85):
            if self.js("document.querySelectorAll('.dots-board .dots-edge').length===24"):
                break
            self.pause(55)
        check=self.js("""JSON.stringify((()=>{
            const board=document.querySelector('.dots-board');
            const edges=[...board.querySelectorAll('.dots-edge')];
            return {dots:board.querySelectorAll('.dots-point').length,
                    edges:edges.length, generic:board.querySelectorAll('.table-cell').length,
                    gray:edges.every(e=>e.classList.contains('dots-owner-0')),
                    positions:new Set(edges.map(e=>e.style.gridRow+':'+e.style.gridColumn)).size,
                    available:edges.filter(e=>!e.disabled).length};
        })())""")
        check=json.loads(check)
        self.assertEqual(check,{"dots":16,"edges":24,"generic":0,"gray":True,
                                "positions":24,"available":24})
        self.js("document.querySelector('[data-move-edge=\"0\"]').click();true")
        for _ in range(85):
            if self.js("document.querySelector('[data-move-edge=\"0\"]').classList.contains('dots-owner-1')"):
                break
            self.pause(55)
        self.assertTrue(self.js("document.querySelector('[data-move-edge=\"0\"]').classList.contains('dots-owner-1')"))
        self.assertTrue(self.js("document.querySelector('[data-move-edge=\"0\"]').disabled"))
        self.assertEqual(self.js("document.querySelectorAll('.dots-board .dots-point').length"),16)

    def test_poker_tournament_has_no_repetitive_cash_warning(self):
        self.controller.engine.create_game("poker",options={"variant":"holdem","hands":5})
        self.start()
        for _ in range(70):
            if self.js("Boolean(document.querySelector('.poker-table'))"):
                break
            self.pause(60)
        self.assertTrue(self.js("Boolean(document.querySelector('.poker-table'))"))
        self.assertFalse(self.js("Boolean(document.querySelector('.poker-table .poker-footnote'))"))
        self.assertTrue(self.js("!/(?:no cash|no prizes)/i.test(document.querySelector('.poker-table').textContent)"))

    def test_classic_world_rules_can_be_selected_from_create_dialog(self):
        self.start()
        self.js("chooseGame({key:'world-conquest',name:'World Conquest'});true")
        self.assertTrue(self.js("document.querySelector('#create-dialog').open"))
        self.assertTrue(self.js("!document.querySelector('#create-world-rules-label').hidden"))
        self.js("document.querySelector('#create-form').elements.world_rules.value='classic';true")
        self.js("document.querySelector('#create-form').requestSubmit();true")
        for _ in range(90):
            if self.js("state.session?.view?.rules==='classic'"):
                break
            self.pause(100)
        self.assertTrue(self.js("state.session?.view?.rules==='classic'"))
        self.assertEqual(self.js("state.session.view.card_count.length"),2)
        self.assertTrue(self.js("Boolean(document.querySelector('.world-map'))"))
        self.assertTrue(self.js("document.querySelector('.world-card-line')?.textContent.includes('Risk cards')"))
        self.assertTrue(self.js("Boolean(document.querySelector('.world-legend'))"))
        self.assertEqual(self.js("document.querySelectorAll('[data-world-region]').length"),42)

    def test_board_first_toggle_frees_height_and_persists(self):
        self.controller.engine.create_game('tic-tac-toe')
        self.browser.resize(1366,850)
        self.start()
        for _ in range(75):
            if self.js("document.querySelector('#board-first-toggle')&&!document.querySelector('#board-first-toggle').hidden"):
                break
            self.pause(60)
        self.assertTrue(self.js("!document.querySelector('#board-first-toggle').hidden"))
        size_before= self.js("getComputedStyle(document.querySelector('.arena-head h1')).fontSize")
        self.js("document.querySelector('#board-first-toggle').click();true")
        self.assertTrue(self.js("document.querySelector('.arena-panel').classList.contains('board-first')"))
        self.assertTrue(self.js("document.querySelector('#board-first-toggle').getAttribute('aria-pressed')==='true'"))
        self.assertTrue(self.js("localStorage.getItem('radio-arcade-board-first-AG7SU')==='1'"))
        size_after=self.js("getComputedStyle(document.querySelector('.arena-head h1')).fontSize")
        self.assertLess(float(size_after[:-2]),float(size_before[:-2]))
        self.browser.reload();self.pause(900)
        self.assertTrue(self.js("document.querySelector('.arena-panel').classList.contains('board-first')"))
        self.js("document.querySelector('#board-first-toggle').click();true")
        self.assertTrue(self.js("!document.querySelector('.arena-panel').classList.contains('board-first')"))


if __name__=='__main__':unittest.main()
