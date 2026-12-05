"""NetBird operator PIN overlay and native HTTP Header Auth are independent."""
from __future__ import annotations
import json
import threading
import time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
import pytest
from radio_arcade.live_feed_client import LiveFeedFollower,auth_header_from_env
from radio_arcade.live_pin import configured_netbird_pin


def test_client_auth_headers_use_explicit_exact_credentials_and_https(monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER',raising=False)
    monkeypatch.delenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',raising=False)
    assert auth_header_from_env('https://arcade-live.ag7su.com/api/live/v1/state')=={}
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','Authorization')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','Bearer local-client-only-token')
    assert auth_header_from_env('https://arcade-live.ag7su.com/api/live/v1/state')=={
        'Authorization':'Bearer local-client-only-token'}
    assert auth_header_from_env('http://127.0.0.1:8767/api/live/v1/state')['Authorization'].startswith('Bearer ')
    with pytest.raises(ValueError,match='HTTPS'):
        auth_header_from_env('http://10.168.1.109:8767/api/live/v1/state')
    with pytest.raises(ValueError,match='HTTPS'):
        auth_header_from_env('http://arcade-live.ag7su.com/api/live/v1/state')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','X-Arcade-Feed-Key')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','a-high-entropy-shared-secret')
    assert auth_header_from_env('https://arcade-live.ag7su.com')=={
        'X-Arcade-Feed-Key':'a-high-entropy-shared-secret'}
    for header in ('Cookie','X-NetBird-User','X-NetBird-Groups','Host',
                   'Bad Name','Authorization\nInjected','Proxy-Authorization'):
        monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER',header)
        with pytest.raises(ValueError):auth_header_from_env('https://arcade-live.ag7su.com')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','X-Arcade-Feed-Key')
    for value in ('x\r\nBad: 123','', 'x'*4097):
        monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',value)
        with pytest.raises(ValueError):auth_header_from_env('https://arcade-live.ag7su.com')


def test_follower_sends_netbird_header_and_never_leaks_it_on_redirect(monkeypatch):
    secret='only-for-arcade-http-tests'
    received=[];redirected=[]
    state={'schema':'radio-arcade.live-cue.v1','active':False}

    class Accept(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            received.append(self.headers.get('X-Arcade-Feed-Key'))
            if received[-1]!=secret:
                self.send_response(401);self.end_headers();return
            payload=json.dumps(state).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(payload)));self.end_headers()
            self.wfile.write(payload)

    class Redirect(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            redirected.append(self.headers.get('X-Arcade-Feed-Key'))
            self.send_response(302)
            self.send_header('Location',f'http://127.0.0.1:{destination.server_port}/steal')
            self.end_headers()

    destination=ThreadingHTTPServer(('127.0.0.1',0),Accept)
    redirect=ThreadingHTTPServer(('127.0.0.1',0),Redirect)
    threads=[]
    for server in (destination,redirect):
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start();threads.append(t)
    try:
        monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','X-Arcade-Feed-Key')
        monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE',secret)
        client=LiveFeedFollower(f'http://127.0.0.1:{destination.server_port}',interval=.05)
        try:
            for _ in range(40):
                if client.current():break
                time.sleep(.025)
            assert client.current()==state
            assert received and all(value==secret for value in received)
            assert secret not in str(client.status())
        finally:client.close()
        received.clear()
        client=LiveFeedFollower(f'http://127.0.0.1:{redirect.server_port}',interval=.05)
        try:
            time.sleep(.15)
            assert redirected
            assert received==[]  # no request to the redirect destination
            assert client.current() is None
            assert secret not in str(client.status())
        finally:client.close()
    finally:
        for server in (destination,redirect):server.shutdown();server.server_close()
        for thread in threads:thread.join(timeout=2)


def test_netbird_stream_pin_is_optional_numeric_and_distinct_from_client_secret(monkeypatch):
    monkeypatch.delenv('RADIO_ARCADE_LIVE_NETBIRD_PIN',raising=False)
    assert configured_netbird_pin() is None
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NETBIRD_PIN','246810')
    assert configured_netbird_pin()=='246810'
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','Bearer DO-NOT-BROADCAST')
    assert configured_netbird_pin()=='246810'
    for bad in ('123','1234567890123','not-a-pin','12 34','１２３４','123\n456'):
        with pytest.raises(ValueError):configured_netbird_pin(bad)


def test_pin_is_not_drawn_even_when_configured(monkeypatch):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from radio_arcade.live_broadcast import BroadcastCanvas
    app=QApplication.instance() or QApplication([])
    class Probe(BroadcastCanvas):
        def __init__(self,*args,**kw):
            self.pills=[]
            super().__init__(*args,**kw)
        def fitted_text(self,p,x,y,label,*args,**kwargs):
            self.pills.append((x,y,label))
            return super().fitted_text(p,x,y,label,*args,**kwargs)
        def pill(self,p,x,y,label,**kwargs):
            self.pills.append((x,y,label))
            return super().pill(p,x,y,label,**kwargs)
    state={'active':False,'round':None,'game':[],'all_time':[],'achievements':[]}
    def paint():
        view=Probe(lambda:state,lambda:{},demo=True)
        view.resize(1280,720);view.show();app.processEvents()
        image=QImage(1280,720,QImage.Format.Format_RGB32)
        view.render(image)
        assert not hasattr(view,'_last_draw_error'),getattr(view,'_last_draw_error',None)
        result=view.pills[:]
        view.close()
        return result
    monkeypatch.setenv('RADIO_ARCADE_LIVE_NETBIRD_PIN','246810')
    monkeypatch.setenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','Bearer private-secret-DO-NOT-PRINT')
    pills=paint()
    # The badge is now a full-width panel, not the previous narrow pill.
    from PySide6.QtGui import QFont,QFontMetrics
    label='DEMO WEB PIN  246810'
    font=QFont('DejaVu Sans',18);font.setBold(True)
    assert QFontMetrics(font).horizontalAdvance(label)+42<=420
    assert not any(' PIN ' in pill[2] for pill in pills)
    assert not any('private-secret' in str(pill) or '246810' in str(pill) for pill in pills)
    monkeypatch.delenv('RADIO_ARCADE_LIVE_NETBIRD_PIN')
    assert not any(' PIN ' in pill[2] for pill in paint())
