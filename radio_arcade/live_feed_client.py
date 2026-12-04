"""Optional background, read-only HTTP follower for Radio Arcade Live clients.

A configured URL never produces an RF transmission. It only informs UI;
joining still requires the player's deliberate existing submit flow.
"""
from __future__ import annotations
import json
import os
import re
import threading
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler

FEED_URL_ENV='RADIO_ARCADE_LIVE_FEED_URL'
AUTH_HEADER_ENV='RADIO_ARCADE_LIVE_FEED_AUTH_HEADER'
AUTH_VALUE_ENV='RADIO_ARCADE_LIVE_FEED_AUTH_VALUE'
_HEADER_RE=re.compile(r'[A-Za-z][A-Za-z0-9-]{0,80}\Z')
_FORBIDDEN_HEADERS={'host','cookie','set-cookie','content-length',
    'proxy-authorization','x-netbird-user','x-netbird-groups','connection',
    'transfer-encoding','origin'}


def auth_headers(url,name='',value=''):
    """Validate a per-host secret without ever returning it to the UI."""
    name=str(name or '').strip()
    value=str(value or '')
    if not name and not value:return {}
    if not name or not value:
        raise ValueError('Both client feed authentication header and value must be configured')
    if not _HEADER_RE.fullmatch(name) or name.lower() in _FORBIDDEN_HEADERS:
        raise ValueError('Invalid or unsafe client feed authentication header name')
    if len(value)>4096 or any(ord(c)<32 or ord(c)==127 for c in value):
        raise ValueError('Invalid client feed authentication value')
    target=urlsplit(url)
    if target.scheme!='https' and target.hostname not in ('localhost','127.0.0.1','::1'):
        raise ValueError('Client feed header authentication requires HTTPS (or local loopback)')
    return {name:value}


def auth_header_from_env(url):
    """Optional exact NetBird Header Auth credential. Never the PIN."""
    return auth_headers(url,os.getenv(AUTH_HEADER_ENV,''),os.getenv(AUTH_VALUE_ENV,''))


class _NoRedirect(HTTPRedirectHandler):
    """Do not forward a privileged header via redirects, even same-host."""
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None



def normalize_url(value):
    if not isinstance(value,str) or not value.strip():return None
    value=value.strip().rstrip('/')
    try:
        parsed=urlsplit(value)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
            return None
    except ValueError:return None
    if parsed.query or parsed.fragment:return None
    if parsed.path in ('','/'):
        return value+'/api/live/v1/state'
    if parsed.path!='/api/live/v1/state':return None
    return value


class LiveFeedFollower:
    def __init__(self,url,interval=5,headers=None):
        self.url=normalize_url(url)
        if not self.url:raise ValueError('Use an http(s) Arcade Live server URL')
        self.interval=interval
        if headers is None:
            self._auth=auth_header_from_env(self.url)
        elif isinstance(headers,dict) and not headers:
            self._auth={}
        elif isinstance(headers,dict) and len(headers)==1:
            name,value=next(iter(headers.items()))
            self._auth=auth_headers(self.url,name,value)
        else:
            raise ValueError('Only one explicitly configured feed authentication header is supported')
        self._opener=build_opener(_NoRedirect())
        self._stop=threading.Event()
        self._lock=threading.Lock()
        self._current=None
        self._error=None
        self._thread=threading.Thread(target=self._run,name='arcade-live-feed-reader',daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                req=Request(self.url,headers={'Accept':'application/json','User-Agent':'RadioArcadeLive/1',**self._auth})
                with self._opener.open(req,timeout=1.5) as response:
                    raw=response.read(128001)
                    if response.status!=200 or len(raw)>128000:raise ValueError('Unusable feed response')
                data=json.loads(raw)
                if not isinstance(data,dict) or data.get('schema')!='radio-arcade.live-cue.v1':
                    raise ValueError('Unsupported public live feed')
                with self._lock:
                    self._current=data
                    self._error=None
            except (OSError,ValueError,TypeError,OverflowError) as ex:
                with self._lock:self._error=str(ex)[:200]
            self._stop.wait(self.interval)

    def current(self):
        with self._lock:return self._current

    def status(self):
        with self._lock:return self._error

    def close(self):
        self._stop.set()
        self._thread.join(timeout=2)


def follower_from_env():
    url=os.getenv(FEED_URL_ENV,'').strip()
    return LiveFeedFollower(url) if url else None
