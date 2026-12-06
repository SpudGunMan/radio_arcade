"""Opt-in, strictly read-only Arcade Live HTTP side channel.

Disabled unless RADIO_ARCADE_LIVE_FEED_ENABLED=1. Default bind 127.0.0.1;
to expose from Docker explicitly configure 0.0.0.0 and a published port.
Zero RF, no control actions, no DB mutation endpoints, no credentials. TLS,
rate limiting, and reverse proxy access controls belong at the gateway.
"""
from __future__ import annotations
import json
import os
import threading
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit

from .live_cues import public_cue
from .live_landing import landing_html,stream_href
from .live_receivers import next_switch

ENABLED_ENV='RADIO_ARCADE_LIVE_FEED_ENABLED'
PORT_ENV='RADIO_ARCADE_LIVE_FEED_PORT'
BIND_ENV='RADIO_ARCADE_LIVE_FEED_BIND'
CORS_ENV='RADIO_ARCADE_LIVE_FEED_CORS_ORIGIN'
STREAM_URL_ENV='RADIO_ARCADE_LIVE_STREAM_URL'
STREAM_LABEL_ENV='RADIO_ARCADE_LIVE_STREAM_LABEL'
NEXT_SHOW_ENV='RADIO_ARCADE_LIVE_NEXT_SHOW_AT'
NEXT_TITLE_ENV='RADIO_ARCADE_LIVE_NEXT_SHOW_TITLE'
DEFAULT_PORT=8767


def enabled():
    return os.getenv(ENABLED_ENV,'').strip().lower() in ('1','true','yes','on')


def _public_schedule():
    """Optional operator-configured next show, never guess one."""
    raw=os.getenv(NEXT_SHOW_ENV,'').strip()
    if not raw:return None
    try:
        parsed=datetime.fromisoformat(raw.replace('Z','+00:00'))
        if parsed.tzinfo is None:return None
        stamp=parsed.astimezone(timezone.utc).timestamp()
    except (ValueError,OverflowError,OSError):return None
    return {'starts_at':stamp,
            'title':os.getenv(NEXT_TITLE_ENV,'Next Arcade Live show').strip()[:120] or 'Next Arcade Live show'}


def _public_recent_event(event):
    if not isinstance(event,dict):return None
    return {'ended':event.get('ended'),'started':event.get('started'),
            'rounds':event.get('rounds',0),
            'leaders':[{'callsign':str(row.get('callsign',''))[:15],
                        'points':row.get('points',0)} for row in event.get('leaders',[])[:5]],
            'last_result':event.get('last_result')}


def _public_scores(rows,profiles):
    leaders=[{'callsign':str(p.get('callsign',''))[:15],'points':p.get('points',0)}
             for p in rows[:15]]
    for player in leaders:
        profile=profiles.get(player['callsign'],{})
        if profile:
            player['team']=profile.get('team')
            player['badges']=[{'id':b['id'],'emoji':b['emoji'],'title':b['title']}
                              for b in profile.get('badges',[])[:12]]
    return leaders

def _public_records(records):
    # Explicit allowlist: never serialize a grid, answer, or raw reception row.
    from math import isfinite
    result={}
    for scope in ('event','all_time'):
        section=records.get(scope)
        if not isinstance(section,dict):continue
        totals=section.get('totals') or {}
        result[scope]={'totals':{k:int(totals.get(k,0)) for k in ('checkins','stations','rounds')}}
        for key in ('longest_distance','lowest_snr','most_checkins','most_receivers'):
            result[scope][key]=[{'callsign':str(row.get('callsign',''))[:15],'value':row['value']}
                for row in section.get(key,[])[:10]
                if type(row.get('value')) in (int,float) and isfinite(row['value'])]
    return result

def public_state(snapshot,receiver=None,*,stream_url=None):
    """Allowlisted public view, not direct SQLite or internal engine snapshot."""
    import time
    data=snapshot or {}
    cue=public_cue(data)
    cue['stream_url']=stream_href(os.getenv(STREAM_URL_ENV,'') if stream_url is None else stream_url)
    cue['schedule']=_public_schedule()
    cue['recent_event']=_public_recent_event(data.get('recent_event'))
    profiles=data.get('profiles',{})
    cue['all_time_leaderboard']=_public_scores(data.get('all_time',[]),profiles)
    cue['records']=_public_records(data.get('records') or {})
    if not cue.get('active'):
        recent=cue.get('recent_event') or {}
        cue['previous_answer']=recent.get('last_result')
        cue['leaderboard']=_public_scores(data.get('game',recent.get('leaders',[])),profiles)
        return cue
    rx=receiver or {}
    r=data.get('round') or {}
    # v0.3.x understands short game-vote codes and uses the feed's options,
    # but rejects extended bitmaps containing newly introduced game types.
    # Keep the offline descriptor on the broadcast; advertise the short code
    # to feed followers on those ballots.
    if cue.get('game')=='game_vote' and cue.get('extended_code'):
        try:
            descriptor=int(cue['extended_code'].replace('-','')[4:],16)
            if descriptor & 0x3ff0:cue['extended_code']=None
        except (ValueError,TypeError):pass
    # Never publish a participant's self-reported grid, precise coordinates,
    # or full list of check-ins. The public leaderboard is already on stream.
    dx=cue.get('dx')
    if isinstance(dx,dict):
        cue['dx']={'checked_in':dx.get('checked_in',0),'located':dx.get('located',0),
                   'self_reported':True,
                   'leaders':[{'callsign':str(p.get('callsign',''))[:15],
                               'km':p.get('km'), 'receiver':str(p.get('receiver',''))[:90],
                               'band':p.get('band'),'points':p.get('points')}
                              for p in dx.get('leaders',[])[:12]]}
    if isinstance(cue.get('geography'),dict) and not r.get('revealed'):
        geo=cue['geography']
        cue['geography']={'mode':geo.get('mode'),'markers':geo.get('markers',[])}
    cue['previous_answer']=data.get('last_result')
    cue['receiver']={
        'name':str(rx.get('receiver') or 'Receiver not reported')[:120],
        'band':str(rx.get('band') or data.get('band') or '')[:20],
        'country':rx.get('country'), 'grid':rx.get('grid'),
        'state':str(rx.get('state') or '')[:40],
    }
    upcoming=next_switch(rx,time.time())
    if upcoming:
        cue['next_receiver']={'name':upcoming['next'],'country':upcoming.get('country'),
                              'grid':upcoming.get('grid'),'seconds':upcoming.get('seconds'),
                              'planned':True}
    cue['leaderboard']=_public_scores(data.get('game',[]),profiles)
    cue['distance_scoring']=True
    cue['checkins']=len(r.get('entries',[]))
    # Do not expose private answer indexes, unannounced next game, metadata
    # from the raw receiver process, client IPs, or event admin controls.
    return cue


class FeedServer:
    def __init__(self,snapshot,receiver=None,*,bind=None,port=None,cors_origin=None,stream_url=None):
        self.snapshot=snapshot
        self.receiver=receiver or (lambda:{})
        bind=bind if bind is not None else os.environ.get(BIND_ENV,'127.0.0.1')
        port=int(port if port is not None else os.environ.get(PORT_ENV,DEFAULT_PORT))
        origin=cors_origin if cors_origin is not None else os.getenv(CORS_ENV,'')
        if origin and (not origin.startswith(('https://','http://')) or '*' in origin):
            raise ValueError('Explicit http(s) CORS origin required; wildcard is unsafe')
        def handler(*args,**kwargs):
            return FeedHandler(*args,feed=self,**kwargs)
        self.httpd=ThreadingHTTPServer((bind,port),handler)
        self.httpd.daemon_threads=True
        self.cors_origin=origin
        self.stream_url=os.getenv(STREAM_URL_ENV,'') if stream_url is None else stream_url
        self.stream_label=os.getenv(STREAM_LABEL_ENV,'Watch Live Stream')
        self.thread=threading.Thread(target=self.httpd.serve_forever,
                   name='arcade-live-readonly-http',daemon=True)
        self.thread.start()

    @property
    def address(self):
        return self.httpd.server_address

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


class FeedHandler(BaseHTTPRequestHandler):
    server_version='ArcadeLive/1'
    def __init__(self,*args,feed,**kwargs):
        self.feed=feed
        super().__init__(*args,**kwargs)

    def log_message(self,fmt,*args):
        # No IP addresses logged by this small read-only service.
        return

    def _headers(self,status,body,content_type):
        self.send_response(status)
        self.send_header('Content-Type',content_type)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store, max-age=0')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if self.feed.cors_origin:self.send_header('Access-Control-Allow-Origin',self.feed.cors_origin)
        self.end_headers()
        if self.command!='HEAD':self.wfile.write(body)

    def do_GET(self):
        path=urlsplit(self.path).path
        if path in ('/','/index.html'):
            body=landing_html(self.feed.stream_url,self.feed.stream_label).encode('utf-8')
            self._headers(200,body,'text/html; charset=utf-8')
            return
        if path in ('/arcade-brand-icon.png','/arcade-brand-logo.png'):
            from pathlib import Path
            body=(Path(__file__).with_name('web_assets')/path[1:]).read_bytes()
            self._headers(200,body,'image/png')
            return
        if path=='/healthz':
            body=b'{"ok":true}'
            self._headers(200,body,'application/json; charset=utf-8')
            return
        if path=='/api/live/v1/state':
            try:
                state=public_state(self.feed.snapshot(),self.feed.receiver(),stream_url=self.feed.stream_url)
                body=json.dumps(state,ensure_ascii=False,separators=(',',':'),
                                allow_nan=False).encode('utf-8')
                if len(body)>128_000:raise ValueError('Public feed response too large')
            except (RuntimeError,ValueError,TypeError,OverflowError):
                self._headers(503,b'{"error":"feed unavailable"}',
                              'application/json; charset=utf-8')
                return
            self._headers(200,body,'application/json; charset=utf-8')
            return
        self._headers(404,b'{"error":"not found"}','application/json; charset=utf-8')

    def do_HEAD(self):self.do_GET()
    def do_POST(self):self._no_write()
    def do_PUT(self):self._no_write()
    def do_PATCH(self):self._no_write()
    def do_DELETE(self):self._no_write()
    def do_OPTIONS(self):self._no_write()
    def _no_write(self):
        self._headers(405,b'{"error":"read only"}', 'application/json; charset=utf-8')


def start_from_env(snapshot,receiver=None):
    if not enabled():return None
    return FeedServer(snapshot,receiver)
