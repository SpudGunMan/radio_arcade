"""Optional DX cluster world leaderboard: HTTP-only community score relay."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from radio_arcade.dx_cluster import build_score_report,post_score_report
from radio_arcade.dx_world_scores import WorldScoreboard,make_scoreboard_app,validate_report
from radio_arcade.store import SessionStore


class DXWorldScoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store=SessionStore(Path(self.temp.name)/'local.sqlite')
        self.addCleanup(self.store.close)
        self.world=WorldScoreboard(Path(self.temp.name)/'cluster.sqlite')
        self.addCleanup(self.world.close)

    def local(self):
        self.store.record_arcade_result('my-geo',19,{'AG7SU':650},
            performance={'AG7SU':{'score':650,'result':'solo'}})
        self.store.hear_arcade_scores('N0AAA',[(19,850),(1,900)],version=2)
        self.store.hear_arcade_scores('N0BBB',[(19,700)],version=2)
        self.store.hear_arcade_scores('K7ABC',[(19,2000)],version=1)
        return build_score_report(self.store,'AG7SU')

    def test_builder_keeps_original_player_callsigns_and_omits_legacy(self):
        report=self.local()
        self.assertEqual(report['reporter'],'AG7SU')
        self.assertEqual(report['scoring_version'],2)
        self.assertEqual(len(report['scores']),4)
        self.assertIn({'player':'AG7SU','game_id':19,'score':650,'source':'witnessed'},report['scores'])
        self.assertIn({'player':'N0AAA','game_id':19,'score':850,'source':'gossip'},report['scores'])
        self.assertNotIn('K7ABC',str(report))
        self.assertEqual(self.world.ingest(report)['accepted'],4)
        board=self.world.leaderboard(game_id=19)['scores']
        self.assertEqual([(x['player'],x['score']) for x in board],
                         [('N0AAA',850),('N0BBB',700),('AG7SU',650)])
        self.assertTrue(all(x['unverified'] for x in board))

    def test_repeat_report_is_idempotent_and_best_monotonic(self):
        report=self.local()
        self.assertEqual(self.world.ingest(report)['accepted'],4)
        self.assertEqual(self.world.ingest(report)['accepted'],0)
        relay={**report,'reporter':'N0BBB','scores':[
            {'player':'N0AAA','game_id':19,'score':850,'source':'gossip'}]}
        self.assertEqual(self.world.ingest(relay)['accepted'],1)
        board=self.world.leaderboard(game_id=19)['scores']
        self.assertEqual(board[0]['reporters'],2)
        relay['scores'][0]['score']=500
        self.assertEqual(self.world.ingest(relay)['accepted'],0)
        self.assertEqual(self.world.leaderboard(game_id=19)['scores'][0]['score'],850)
        relay['scores'][0]['score']=999
        self.assertEqual(self.world.ingest(relay)['accepted'],1)
        self.assertEqual(self.world.leaderboard(game_id=19)['scores'][0]['score'],999)

    def test_server_wsgi_routes_and_public_markup(self):
        app=make_scoreboard_app(self.world)
        report=self.local()
        def call(method,path,body=None,query=''):
            data=json.dumps(body).encode() if body is not None else b''
            env={'REQUEST_METHOD':method,'PATH_INFO':path,'QUERY_STRING':query,
                 'CONTENT_LENGTH':str(len(data)),'wsgi.input':io.BytesIO(data)}
            result=[]
            def start(status,headers):result.append((status,dict(headers)))
            payload=b''.join(app(env,start))
            return result[0][0],result[0][1],payload
        status,_,body=call('POST','/api/arcade/scores',report)
        self.assertEqual(status,'200 OK')
        self.assertEqual(json.loads(body)['accepted'],4)
        status,_,body=call('GET','/api/arcade/leaderboard',query='game_id=19')
        self.assertEqual(status,'200 OK')
        self.assertEqual(json.loads(body)['scores'][0]['player'],'N0AAA')
        status,_,body=call('GET','/arcade/scoreboard')
        self.assertEqual(status,'200 OK')
        self.assertIn(b'Radio Arcade World Scoreboard',body)
        self.assertIn(b'N0AAA',body)
        self.assertIn(b'Globus Geography',body)
        self.assertIn(b'unverified',body)
        status,_,body=call('POST','/api/arcade/scores',{'format':4})
        self.assertEqual(status,'400 Bad Request')
        status,_,_=call('GET','/api/arcade/none')
        self.assertEqual(status,'404 Not Found')

    def test_bad_inputs_and_insecure_remote_endpoint_rejected(self):
        report=self.local()
        with self.assertRaisesRegex(ValueError,'HTTPS'):
            post_score_report('http://cluster.example.org',report)
        with self.assertRaisesRegex(ValueError,'HTTPS'):
            post_score_report('file:///etc/passwd',report)
        with self.assertRaises(ValueError):
            post_score_report('https://alice:password@cluster.example.org',report)
        for broken in [
          {**report,'reporter':'AG7SU','scores':report['scores']+[report['scores'][0]]},
          {**report,'scores':[{'player':'N0AAA','game_id':19,'score':1100,'source':'gossip'}]},
          {**report,'scores':[{'player':'AG7SU','game_id':19,'score':10,'source':'gossip'}]},
          {**report,'scoring_version':1},
          {**report,'scores':[{'player':'N0AAA','game_id':True,'score':10,'source':'gossip'}]},
        ]:
            with self.subTest(broken=broken),self.assertRaises(ValueError):
                validate_report(broken)
        self.assertEqual(self.world.leaderboard()['scores'],[])

    def test_web_upload_requires_explicit_post_and_uses_configured_cluster(self):
        from radio_arcade.practice import PracticeService
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{'RADIO_ARCADE_HOME':directory}):
            controller=WebController(Settings(callsign='AG7SU',transport='practice',
                                 dx_cluster_url='https://cluster.example.org'),
                                 service_factory=lambda _:PracticeService('AG7SU'),
                                 settings_path=str(Path(directory)/'settings.json'))
            try:
                controller.engine.store.record_arcade_result('own-run',19,{'AG7SU':600},
                    performance={'AG7SU':{'score':600,'result':'solo'}})
                controller.engine.store.hear_arcade_scores('N0AAA',[(19,850)],version=2)
                with patch('radio_arcade.dx_cluster.post_score_report',
                           return_value={'ok':True,'accepted':2}) as send:
                    self.assertEqual(controller.dispatch('GET','/api/leaderboard',b'')[0],200)
                    self.assertEqual(controller.dispatch('GET','/api/state',b'')[0],200)
                    send.assert_not_called()
                    status,body=controller.dispatch('POST',
                        '/api/leaderboard/world/report',b'{}')
                    self.assertEqual(status,200)
                    self.assertEqual(body['submitted'],2)
                    self.assertEqual(body['reported'],2)
                    self.assertTrue(body['unverified'])
                    self.assertEqual(body['world_scoreboard'],
                                     'https://cluster.example.org/arcade/scoreboard')
                    send.assert_called_once()
                    self.assertEqual(send.call_args.args[0],
                                     'https://cluster.example.org')
                    payload=send.call_args.args[1]
                    self.assertEqual(payload['reporter'],'AG7SU')
                    self.assertEqual({(r['player'],r['score']) for r in payload['scores']},
                                     {('AG7SU',600),('N0AAA',850)})
            finally:controller.close()

    def test_web_no_cluster_url_does_not_post(self):
        from radio_arcade.practice import PracticeService
        from radio_arcade.settings import Settings
        from radio_arcade.web import WebController
        with tempfile.TemporaryDirectory() as directory, patch.dict('os.environ',{'RADIO_ARCADE_HOME':directory}):
            controller=WebController(Settings(callsign='AG7SU',transport='practice'),
                service_factory=lambda _:PracticeService('AG7SU'),
                settings_path=str(Path(directory)/'settings.json'))
            try:
                with patch('radio_arcade.dx_cluster.post_score_report') as send:
                    status,response=controller.dispatch('POST',
                        '/api/leaderboard/world/report',b'{}')
                    self.assertEqual(status,400)
                    self.assertIn('DX Cluster URL',response['error'])
                    send.assert_not_called()
            finally:controller.close()

    def test_many_heard_scores_are_batched_over_http_not_radio(self):
        for i in range(160):
            self.store.hear_arcade_scores(f'K{i:04d}',[(19,100+i)],version=2)
        report=build_score_report(self.store,'AG7SU')
        self.assertEqual(len(report['scores']),160)
        def response(_req,timeout):
            return _MockResponse(len(json.loads(_req.data)['scores']))
        class _MockResponse:
            def __init__(self,entries):self.entries=entries
            def __enter__(self):return io.BytesIO(json.dumps(
                {'ok':True,'accepted':self.entries}).encode())
            def __exit__(self,*args):return False
        with patch('radio_arcade.dx_cluster.urlopen',side_effect=response) as sender:
            result=post_score_report('https://cluster.example.org',report)
            self.assertEqual(sender.call_count,2)
            sizes=[len(json.loads(c.args[0].data)['scores']) for c in sender.call_args_list]
            self.assertEqual(sizes,[128,32])
            self.assertEqual(result['accepted'],160)
            self.assertEqual(result['received'],160)

    def test_client_post_is_explicit_and_single_http_request(self):
        report=self.local()
        with patch('radio_arcade.dx_cluster.urlopen') as urlopen:
            urlopen.return_value.__enter__.return_value=io.BytesIO(
                json.dumps({'ok':True,'accepted':4}).encode())
            result=post_score_report('https://cluster.example.org/',report)
            self.assertEqual(result['accepted'],4)
            self.assertEqual(urlopen.call_count,1)
            req=urlopen.call_args.args[0]
            self.assertEqual(req.full_url,'https://cluster.example.org/api/arcade/scores')
            self.assertEqual(req.get_method(),'POST')
            self.assertEqual(json.loads(req.data)['scores'],report['scores'])
        self.assertEqual(self.world.leaderboard()['scores'],[])


if __name__=='__main__':unittest.main()
