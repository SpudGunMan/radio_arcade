"""Contract tests against Ragtime's merged Globus Python SDK (PR #250).

Run with PYTHONPATH pointing to Ragtime >= 1.8.0, e.g.:
  PYTHONPATH=/path/to/ragtime/plugins/python:. python -m unittest tests.test_globus_final_api

Unlike the older adapter tests, these use actual Plugin, GlobusClick,
FakeRagtime RPC validation, wire dispatch and capability negotiation.
"""
import tempfile
import unittest

from radio_arcade.ragtime_integration import RagtimeArcade
from radio_arcade.geo_challenge_ragtime import LAYER as GEO_LAYER, TAB as GEO_TAB
from radio_arcade.world_globus import REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER

try:
    from ragtime_plugin import FakeRagtime, Plugin, pair, pump, globus
except ImportError:
    FakeRagtime = None


@unittest.skipUnless(FakeRagtime and hasattr(FakeRagtime, 'globus_click'),
                     'Requires the merged Ragtime Globus SDK 1.8.0 or newer')
class FinalGlobusApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_a = tempfile.TemporaryDirectory()
        self.temp_b = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_a.cleanup)
        self.addCleanup(self.temp_b.cleanup)
        self.a = FakeRagtime(call='AG7SU', app=1)
        self.b = FakeRagtime(call='K7ABC', app=1)
        self.pa = Plugin(app=1, name='Radio Arcade', version='0.3.1', max_data=240)
        self.pb = Plugin(app=1, name='Radio Arcade', version='0.3.1', max_data=240)
        self.aa = RagtimeArcade(self.pa, data_dir=self.temp_a.name, enable_web=False)
        self.ab = RagtimeArcade(self.pb, data_dir=self.temp_b.name, enable_web=False)
        self.a.attach(self.pa)
        self.b.attach(self.pb)
        pair(self.a, self.b)
        pump(self.a, self.b)
        self.addCleanup(self.shutdown)
        self.assertTrue(self.pa.has_globus)
        self.assertTrue(self.pb.has_globus)
        self.assertTrue(self.aa.world_globus.available())
        self.assertTrue(self.aa.geo_challenge.available())

    def shutdown(self):
        self.pa.stop()
        self.pb.stop()
        pump(self.a, self.b)

    def start_world_match(self):
        sid = self.aa.engine.create_game('world-conquest', peer='K7ABC')
        pump(self.a, self.b)
        self.ab.engine.accept_invite(sid)
        pump(self.a, self.b)
        if self.aa.engine.session(sid)['status'] == 'lobby':
            self.aa.engine.start_game(sid)
            pump(self.a, self.b)
        self.assertEqual(self.aa.engine.session(sid)['status'], 'active')
        self.assertEqual(self.ab.engine.session(sid)['status'], 'active')
        return sid

    def test_world_conquest_layers_clicks_and_capability_use_actual_sdk(self):
        sid = self.start_world_match()
        selected = self.aa if self.aa.engine.session(sid)['current_player'] == 'AG7SU' else self.ab
        fake = self.a if selected is self.aa else self.b
        selected.tabs.show_game(sid)
        pump(self.a, self.b)
        baseline = (len(self.a.sent), len(self.b.sent))
        self.assertTrue(selected.world_globus.toggle(sid))
        pump(self.a, self.b)
        self.assertEqual(fake.errors, [])  # Real SDK + Fake layer validation.
        self.assertEqual(set(fake.globus_layers), {REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER})
        counts = [globus.places_in(fake.globus_layers[layer]['marks'])
                  for layer in (REGIONS_LAYER, ARMIES_LAYER, FOCUS_LAYER)]
        self.assertLessEqual(sum(counts), globus.MAX_PLACES)
        self.assertLessEqual(sum(len(layer['marks']) for layer in fake.globus_layers.values()),
                             globus.MAX_MARKS)
        row = selected.engine.session(sid)
        view = row['view']
        territory = next(r for r in view['regions'] if r['owner'] == view['turn_seat'])
        self.assertTrue(fake.globus_click(territory['lat'], territory['lon'],
                                          mark=(REGIONS_LAYER, 'wc:r:%d:0' % territory['id'])))
        pump(self.a, self.b)
        self.assertEqual(selected.tabs.world_plan['game:' + sid]['selected'], territory['id'])
        self.assertEqual((len(self.a.sent), len(self.b.sent)), baseline)
        self.assertEqual(fake.errors, [])
        self.assertTrue(selected.world_globus.toggle(sid))
        pump(self.a, self.b)
        self.assertEqual(fake.globus_layers, {})

    def test_context_menu_controls_compact_globus_only_map_and_committed_moves(self):
        sid=self.start_world_match()
        active=self.aa if self.aa.engine.session(sid)['current_player']=='AG7SU' else self.ab
        fake=self.a if active is self.aa else self.b
        opponent=self.ab if active is self.aa else self.aa
        tab='game:'+sid
        active.tabs.show_game(sid)
        pump(self.a,self.b)
        fake.paint(tab,width=760,height=650)
        self.assertTrue(active.tabs.hitboxes[tab]['polygons'])
        # Turn on Globus through the *actual native button*, not just the
        # adapter. The second map must disappear while the commands remain.
        fake.control(tab,'globus')
        pump(self.a,self.b)
        self.assertTrue(active.world_globus.enabled_for(sid))
        self.assertEqual(set(fake.globus_layers),{REGIONS_LAYER,ARMIES_LAYER,FOCUS_LAYER})
        self.assertEqual(fake.errors,[])
        fake.paint(tab,width=760,height=650)
        self.assertEqual(active.tabs.hitboxes[tab]['polygons'],[])
        labels=[op[3] for op in fake.paint(tab,width=760,height=650) if op[0]=='text']
        self.assertTrue(any('WORLD MAP ON GLOBUS' in label for label in labels))
        self.assertTrue(any('right-click' in label for label in labels))
        self.assertEqual(fake.find_control(tab,'globus')['label'],'↩ Back to map')
        self.assertEqual(len(fake.globus_menu_items),6)
        self.assertIn('wc:add-rest',[i['id'] for i in fake.globus_menu_items])
        self.assertIn('wc:commit',[i['id'] for i in fake.globus_menu_items])
        territory=next(r for r in active.engine.session(sid)['view']['regions']
                       if r['owner']==active.engine.session(sid)['view']['turn_seat'])
        mark=(REGIONS_LAYER,'wc:r:%d:0' % territory['id'])
        first=(len(self.a.sent),len(self.b.sent))
        fake.globus_menu('wc:add-rest',territory['lat'],territory['lon'],mark=mark)
        pump(self.a,self.b)
        plan=active.tabs.world_plan[tab]
        self.assertEqual(plan['selected'],territory['id'])
        self.assertGreater(plan['alloc'][territory['id']],0)
        fake.paint(tab,width=760,height=650)
        self.assertTrue(active.tabs.hitboxes[tab]['controls'])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),first)
        # Other plugin marks and empty globe must not mutate the plan.
        active.world_globus.menu_selected('wc:add-one',
            {'mark':{'layer':'unrelated-plugin','id':'wc:r:%d:0'%territory['id']}})
        fake.globus_menu('wc:add-one',territory['lat'],territory['lon'])
        pump(self.a,self.b)
        self.assertEqual(plan['alloc'][territory['id']],
                         active.engine.session(sid)['view']['remaining'])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),first)
        # A deliberate RF-marked menu action advances both stations once.
        fake.globus_menu('wc:commit',territory['lat'],territory['lon'],mark=mark)
        pump(self.a,self.b)
        self.assertEqual(active.engine.session(sid)['revision'],1)
        self.assertEqual(active.engine.session(sid)['state'],opponent.engine.session(sid)['state'])
        view=active.engine.session(sid)['view']
        self.assertEqual(view['phase'],'attack')
        self.assertEqual([i['id'] for i in fake.globus_menu_items],
            ['wc:open','wc:select','wc:source','wc:target','wc:attack','wc:attack-all','wc:attack-end'])
        source=next(r for r in view['regions'] if r['owner']==view['turn_seat'] and
                    r['armies']>1 and any(view['regions'][t]['owner']!=view['turn_seat']
                                          for t in r['neighbors']))
        target=next(view['regions'][t] for t in source['neighbors']
                    if view['regions'][t]['owner']!=view['turn_seat'])
        source_mark=(REGIONS_LAYER,'wc:r:%d:0'%source['id'])
        target_mark=(ARMIES_LAYER,'wc:a:%d'%target['id'])
        before=(len(self.a.sent),len(self.b.sent))
        fake.globus_menu('wc:source',source['lat'],source['lon'],mark=source_mark)
        fake.globus_menu('wc:target',target['lat'],target['lon'],mark=target_mark)
        pump(self.a,self.b)
        self.assertEqual(active.tabs.world_plan[tab]['source'],source['id'])
        self.assertEqual(active.tabs.world_plan[tab]['target'],target['id'])
        self.assertEqual((len(self.a.sent),len(self.b.sent)),before)
        # A direct non-owning 'source' must never override the staged source.
        fake.globus_menu('wc:source',target['lat'],target['lon'],mark=target_mark)
        pump(self.a,self.b)
        self.assertEqual(active.tabs.world_plan[tab]['source'],source['id'])
        fake.globus_menu('wc:attack',target['lat'],target['lon'],mark=target_mark)
        pump(self.a,self.b)
        left=active.engine.session(sid)
        right=opponent.engine.session(sid)
        self.assertEqual(left['revision'],2)
        self.assertEqual(left['state'],right['state'])
        self.assertEqual(left['last_dice'],right['last_dice'])
        self.assertIsNotNone(left['last_dice'])
        self.assertEqual(fake.errors,[])
        # Switching back removes all menu items and restores the native map.
        fake.control(tab,'globus')
        pump(self.a,self.b)
        self.assertFalse(active.world_globus.enabled_for(sid))
        self.assertEqual(fake.globus_menu_items,[])
        self.assertEqual(fake.globus_layers,{})
        fake.paint(tab,width=760,height=650)
        self.assertTrue(active.tabs.hitboxes[tab]['polygons'])
        self.assertEqual(fake.find_control(tab,'globus')['label'],'🌍 Play on Globus')

    def test_context_menu_cleared_on_geography_switch(self):
        sid=self.start_world_match()
        self.aa.tabs.show_game(sid)
        pump(self.a,self.b)
        self.assertTrue(self.aa.world_globus.toggle(sid))
        pump(self.a,self.b)
        self.assertTrue(self.a.globus_menu_items)
        self.assertTrue(self.aa.geo_challenge.open())
        pump(self.a,self.b)
        self.a.control(GEO_TAB,'geo-start')
        pump(self.a,self.b)
        self.assertFalse(self.aa.world_globus.enabled_for(sid))
        self.assertEqual(self.a.globus_menu_items,[])
        self.assertNotIn(REGIONS_LAYER,self.a.globus_layers)
        self.assertIn(GEO_LAYER,self.a.globus_layers)
        self.assertEqual(self.a.errors,[])

    def test_geography_clicked_anywhere_and_reveal_real_sdk(self):
        baseline = (len(self.a.sent), len(self.b.sent))
        self.assertTrue(self.aa.geo_challenge.open())
        pump(self.a, self.b)
        self.a.control(GEO_TAB, 'geo-mode', 'dxcc', 'change')
        self.a.control(GEO_TAB, 'geo-start')
        pump(self.a, self.b)
        game = self.aa.geo_challenge.game
        self.assertIsNotNone(game)
        self.assertEqual(game.mode, 'dxcc')
        self.assertEqual(game.phase, 'question')
        self.assertIn(GEO_LAYER, self.a.globus_layers)
        self.assertEqual(self.a.globus_layers[GEO_LAYER]['marks'], [])
        self.assertEqual(self.a.errors, [])
        # This is a click on an unmarked place, sent as a real GlobusClick.
        q = game.questions[0]
        self.assertTrue(self.a.globus_click(q.lat, q.lon))
        pump(self.a, self.b)
        self.assertEqual(game.phase, 'feedback')
        marks = self.a.globus_layers[GEO_LAYER]['marks']
        self.assertEqual({m['id'] for m in marks}, {'geo-target', 'geo-guess', 'geo-distance'})
        self.assertEqual(self.a.errors, [])
        self.assertEqual((len(self.a.sent), len(self.b.sent)), baseline)
        self.a.control(GEO_TAB, 'geo-next')
        pump(self.a, self.b)
        self.assertEqual(game.phase, 'question')
        self.assertEqual(self.a.globus_layers[GEO_LAYER]['marks'], [])
        self.a.close_tab(GEO_TAB)
        pump(self.a, self.b)
        self.assertIsNone(self.aa.geo_challenge.game)
        self.assertNotIn(GEO_LAYER, self.a.globus_layers)

    def test_globus_host_capability_and_simultaneous_game_safety(self):
        sid = self.start_world_match()
        self.aa.tabs.show_game(sid)
        pump(self.a, self.b)
        self.assertTrue(self.aa.geo_challenge.open())
        pump(self.a, self.b)
        self.a.control(GEO_TAB, 'geo-start')
        pump(self.a, self.b)
        self.assertEqual(self.aa.geo_challenge.game.phase, 'question')
        self.assertFalse(self.aa.world_globus.toggle(sid))
        self.assertIsNone(self.aa.world_globus.session_id)
        self.aa.tabs.changed(sid)
        pump(self.a, self.b)
        globe_button = self.a.find_control('game:' + sid, 'globus')
        self.assertIsNotNone(globe_button)
        self.assertFalse(globe_button.get('enabled', True))
        self.assertIn('Geography', globe_button.get('tip', ''))
        self.assertIn(GEO_LAYER, self.a.globus_layers)
        # Even a click on World Conquest's former mark is a SOLO guess
        # while Geography is active; World Conquest never sends a game move.
        start_rev = self.aa.engine.session(sid)['revision']
        self.assertTrue(self.a.globus_click(42., -100.))
        pump(self.a, self.b)
        self.assertEqual(self.aa.geo_challenge.game.phase, 'feedback')
        self.assertEqual(self.aa.engine.session(sid)['revision'], start_rev)
        self.a.close_tab(GEO_TAB)
        pump(self.a, self.b)
        # A host with an SDK but without the actual capability cannot use
        # Globus; this is negotiated by the real hello flag.
        self.pa.has_globus = False
        self.assertFalse(self.aa.world_globus.available())
        self.assertFalse(self.aa.geo_challenge.available())
        self.assertFalse(self.aa.world_globus.toggle(sid))


if __name__ == '__main__':
    unittest.main()
