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
