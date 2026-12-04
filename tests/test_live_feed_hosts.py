"""Saved multi-host feeds; manual code play and per-host credentials survive restart."""
from __future__ import annotations
import json,os,stat,time,threading
from pathlib import Path
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import pytest
from radio_arcade.live_feed_hosts import ShowHosts,host_config_path
from radio_arcade.live_feed_client import normalize_url
from radio_arcade.live_games import submission
from radio_arcade.wire import encode


def station(tmp_path,call='AG7SU'):
    return SimpleNamespace(callsign=call,store=SimpleNamespace(path=tmp_path/'arcade.db'))


@pytest.fixture
def listener():
    servers=[]
    threads=[]
    seen=[]
    def spawn(tag):
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def do_GET(self):
                seen.append((tag,self.headers.get('X-Arcade-Feed-Key'),self.path))
                body=json.dumps({'schema':'radio-arcade.live-cue.v1','active':True,
                    'title':tag,'round_code':'1ABC','extended_code':'1ABC-4000'}).encode()
                self.send_response(200);self.send_header('Content-Type','application/json')
                self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        server=ThreadingHTTPServer(('127.0.0.1',0),Endpoint)
        servers.append(server)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start();threads.append(thread)
        return f'http://127.0.0.1:{server.server_port}'
    yield spawn,seen
    for server in servers:server.shutdown();server.server_close()
    for thread in threads:thread.join(timeout=3)


def wait_until(predicate,tries=80):
    for i in range(tries):
        if predicate():return True
        time.sleep(.03)
    return False


def test_profiles_remember_selected_host_per_callsign_and_secret_protection(tmp_path,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_URL',raising=False)
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER',raising=False)
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',raising=False)
    engine=station(tmp_path)
    hosts=ShowHosts(engine)
    assert hosts.label=='AG7SU Arcade Live' and hosts.connected
    assert hosts.choices()==[('@ag7su','AG7SU Arcade Live'),('','Manual / offline')]
    hosts.save_profile('DX Net','https://dx.example.com','X-Arcade-Feed-Key','SECRET-111')
    hosts.save_profile('Trivia Net','https://trivia.example.com','Authorization','Bearer SECRET-222')
    assert hosts.selected=='Trivia Net'
    assert hosts.selected_profile()=={'name':'Trivia Net','url':'https://trivia.example.com',
        'header_name':'Authorization','has_secret':True}
    path=host_config_path(engine)
    assert path.exists() and stat.S_IMODE(path.stat().st_mode)==0o600
    assert 'SECRET-111' in path.read_text()  # owner-only local file, not a keyring
    assert 'SECRET' not in str(hosts.selected_profile())
    hosts.set_selected('DX Net')
    assert hosts.label=='DX Net'
    hosts.close()
    reopened=ShowHosts(engine)
    assert reopened.selected=='DX Net'
    assert len(reopened.profiles)==2
    reopened.set_selected('')
    assert not reopened.connected and reopened.current() is None
    assert encode(submission('AG7SU','1ABC-4000','A'))==encode(submission('AG7SU','1ABC','A'))
    reopened.remove_profile('DX Net')
    assert 'DX Net' not in reopened.profiles
    reopened.close()
    other=ShowHosts(station(tmp_path,'N0AAA'))
    assert other.profiles=={} and other.selected=='@ag7su'
    other.close()


def test_host_switch_never_crosses_credential_boundaries(tmp_path,listener,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_URL',raising=False)
    first,seen=listener
    url_a=first('Station A')
    url_b=first('Station B')
    h=ShowHosts(station(tmp_path))
    h.save_profile('A',url_a,'X-Arcade-Feed-Key','alpha-secret')
    assert wait_until(lambda:h.current() and h.current()['title']=='Station A')
    h.save_profile('B',url_b,'X-Arcade-Feed-Key','beta-secret')
    assert wait_until(lambda:h.current() and h.current()['title']=='Station B')
    h.set_selected('A')
    assert wait_until(lambda:h.current() and h.current()['title']=='Station A')
    h.set_selected('')
    assert h.current() is None
    h.close()
    assert seen
    assert all(secret==('alpha-secret' if tag=='Station A' else 'beta-secret') for tag,secret,_ in seen)
    assert all(path=='/api/live/v1/state' for _,_,path in seen)


def test_config_validation_and_edits_are_explicit(tmp_path,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_URL',raising=False)
    h=ShowHosts(station(tmp_path))
    for url in ('ftp://example.org','https://user:pass@example.org','https://host/?x=1',
                'javascript:alert(1)','http://public.example.org'):
        if url=='http://public.example.org':
            with pytest.raises(ValueError,match='HTTPS'):
                h.save_profile('bad',url,'Authorization','Bearer x')
        else:
            with pytest.raises(ValueError):h.save_profile('bad',url)
    h.save_profile('Club','https://club.example.org','Authorization','Bearer one')
    h.save_profile('New Club','https://club.example.org','Authorization','',
                   original='Club',keep_secret=True)
    assert 'Club' not in h.profiles
    assert h.profiles['New Club']['header_value']=='Bearer one'
    with pytest.raises(ValueError,match='already exists'):
        h.save_profile('New Club','https://other.example.org')
    with pytest.raises(ValueError):h.set_selected('Missing')
    h.close()


def test_existing_env_config_as_optional_default_and_no_config_file(tmp_path,monkeypatch):
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_URL','http://127.0.0.1:9')
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER',raising=False)
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',raising=False)
    h=ShowHosts(station(tmp_path))
    assert h.selected=='@env' and ('@env','Default configured feed') in h.choices()
    h.set_selected('')
    h.close()
    next_=ShowHosts(station(tmp_path))
    assert next_.selected=='' and not next_.connected
    next_.close()


def test_symlink_secret_target_is_refused(tmp_path,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_URL',raising=False)
    engine=station(tmp_path)
    path=host_config_path(engine)
    target=tmp_path/'do-not-overwrite'
    target.write_text('something important')
    path.symlink_to(target)
    h=ShowHosts(engine)
    with pytest.raises(ValueError,match='symlink'):
        h.save_profile('Club','https://club.example.org')
    assert target.read_text()=='something important'
    h.close()


def test_standalone_gui_password_mask_and_persistence(tmp_path,monkeypatch):
    qt=pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication,QLineEdit
    from radio_arcade.live_feed_settings_ui import ShowHostSettingsDialog
    app=QApplication.instance() or QApplication([])
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_URL',raising=False)
    hosts=ShowHosts(station(tmp_path))
    dialog=ShowHostSettingsDialog(hosts)
    assert dialog.secret.echoMode()==QLineEdit.EchoMode.Password
    dialog.name.setText('Pacific SDR')
    dialog.url.setText('https://pacific.example.com')
    dialog.header.setText('X-Arcade-Feed-Key')
    dialog.secret.setText('private-key')
    dialog.save_profile()
    assert hosts.selected=='Pacific SDR'
    other=ShowHostSettingsDialog(hosts)
    assert other.name.text()=='Pacific SDR'
    assert other.secret.text()==''
    assert other.header.text()=='X-Arcade-Feed-Key'
    assert hosts.profiles['Pacific SDR']['header_value']=='private-key'
    other.close();hosts.close()


def test_ag7su_builtin_host_is_default_with_env_referenced_secret(tmp_path,monkeypatch):
    from radio_arcade.live_feed_client import auth_headers
    for key in ('RADIO_ARCADE_LIVE_FEED_URL','RADIO_ARCADE_LIVE_FEED_AUTH_HEADER',
                'RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',
                'RADIO_ARCADE_AG7SU_AUTH_HEADER','RADIO_ARCADE_AG7SU_AUTH_VALUE'):
        monkeypatch.delenv(key,raising=False)
    engine=station(tmp_path)
    hosts=ShowHosts(engine)
    assert hosts.selected=='@ag7su'
    assert hosts.selected_profile()=={'name':'AG7SU Arcade Live',
        'url':'https://arcade-live.ag7su.com','header_name':'','has_secret':False}
    assert ('@ag7su','AG7SU Arcade Live') in hosts.choices()
    hosts.close()
    monkeypatch.setenv('RADIO_ARCADE_AG7SU_AUTH_HEADER','X-Arcade-Feed-Key')
    monkeypatch.setenv('RADIO_ARCADE_AG7SU_AUTH_VALUE','LOCAL-TEST-SECRET-NEVER-IN-GIT')
    hosts=ShowHosts(engine)
    assert hosts.selected=='@ag7su'
    assert hosts.selected_profile()['has_secret'] is True
    header,value=hosts._ag7su_auth()
    assert auth_headers('https://arcade-live.ag7su.com',header,value)=={
        'X-Arcade-Feed-Key':'LOCAL-TEST-SECRET-NEVER-IN-GIT'}
    assert 'LOCAL-TEST-SECRET-NEVER-IN-GIT' not in str(hosts.selected_profile())
    assert not host_config_path(engine).exists()  # bundled config needs no file
    hosts.set_selected('')
    hosts.close()
    content=host_config_path(engine).read_text()
    assert 'LOCAL-TEST-SECRET-NEVER-IN-GIT' not in content
    assert '@ag7su' not in content or 'header_value' not in content
    hosts=ShowHosts(engine)
    assert hosts.selected==''  # previous manual override persists
    hosts.close()


def test_built_in_does_not_borrow_secrets_from_unrelated_feed(tmp_path,monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_AG7SU_AUTH_HEADER',raising=False)
    monkeypatch.delenv('RADIO_ARCADE_AG7SU_AUTH_VALUE',raising=False)
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_URL','https://club.example.com')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','X-Arcade-Feed-Key')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','CLUB-ONLY-SECRET')
    h=ShowHosts(station(tmp_path))
    assert h.selected=='@env'
    h.set_selected('@ag7su')
    assert h.selected_profile()['has_secret'] is False
    assert h._ag7su_auth()==('','')
    h.close()
