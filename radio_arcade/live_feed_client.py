"""Optional background, read-only HTTP follower for Radio Arcade Live clients.

A configured URL never produces an RF transmission. It only informs UI;
joining still requires the player's deliberate existing submit flow.
"""
from __future__ import annotations
import json
import os
import threading
from urllib.parse import urlsplit
from urllib.request import Request,urlopen

FEED_URL_ENV='RADIO_ARCADE_LIVE_FEED_URL'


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
    def __init__(self,url,interval=5):
        self.url=normalize_url(url)
        if not self.url:raise ValueError('Use an http(s) Arcade Live server URL')
        self.interval=interval
        self._stop=threading.Event()
        self._lock=threading.Lock()
        self._current=None
        self._error=None
        self._thread=threading.Thread(target=self._run,name='arcade-live-feed-reader',daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                req=Request(self.url,headers={'Accept':'application/json','User-Agent':'RadioArcadeLive/1'})
                with urlopen(req,timeout=1.5) as response:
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
