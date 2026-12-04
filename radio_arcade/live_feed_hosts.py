"""Persistent, optional Arcade Live show-host profiles.

Multiple web feeds may be saved locally and switched without changing the RF
protocol. A selected feed is a *viewer helper*, not a game session or a TX
permission. The manual/offline mode always remains usable.

Credentials are local secrets in a per-callsign, mode-0600 JSON file. They
are NEVER returned to the UI (except when passed to the HTTP reader), are
never written into a URL, and are never transmitted over the radio.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .live_feed_client import LiveFeedFollower, normalize_url, auth_headers

MAX_PROFILES=24
_ENV_KEY='@env'
_AG7SU_KEY='@ag7su'
_AG7SU_URL='https://arcade-live.ag7su.com'
_AG7SU_NAME='AG7SU Arcade Live'
_AG7SU_HEADER_ENV='RADIO_ARCADE_AG7SU_AUTH_HEADER'
_AG7SU_VALUE_ENV='RADIO_ARCADE_AG7SU_AUTH_VALUE'
_MANUAL_KEY=''


def host_config_path(engine):
    store=getattr(engine,'store',None)
    path=getattr(store,'path',None)
    if path is None:return None
    call=re.sub(r'[^A-Z0-9-]','_',str(engine.callsign).upper())[:18]
    return Path(path).parent / f'live-feed-hosts-{call}.json'


def validate_host(name,url,header_name='',header_value=''):
    name=str(name).strip()
    if not 1<=len(name)<=48 or any(ord(c)<32 or ord(c)==127 for c in name):
        raise ValueError('Use a host name of 1–48 printable characters')
    if name.startswith('@'):
        raise ValueError('Host names may not start with @')
    url=str(url).strip()
    normalized=normalize_url(url)
    if not normalized or len(url)>512:
        raise ValueError('Enter a valid http(s) feed URL, without credentials or query parameters')
    # Do not allow extra path segments or use a privileged endpoint.
    header_name=str(header_name or '').strip()
    header_value=str(header_value or '')
    auth_headers(normalized,header_name,header_value)  # validates TLS + header
    return dict(name=name,url=url.rstrip('/'),header_name=header_name,header_value=header_value)


class ShowHosts:
    def __init__(self,engine):
        self.path=host_config_path(engine)
        self.profiles={}
        # Keep an operator-configured feed as the initial selection in the
        # isolated demo; otherwise choose the public AG7SU show by default.
        self.selected=_ENV_KEY if os.getenv('RADIO_ARCADE_LIVE_FEED_URL','') else _AG7SU_KEY
        self._follower=None
        self._error=None
        self._read()
        self._connect()

    def _read(self):
        if self.path is None or not self.path.exists():return
        try:
            raw=self.path.read_bytes()
            if len(raw)>140_000:raise ValueError('Feed-host settings file is too large')
            data=json.loads(raw)
            if not isinstance(data,dict) or data.get('version')!=1:
                raise ValueError('Unsupported feed-host settings version')
            profiles=data.get('profiles',[])
            if not isinstance(profiles,list) or len(profiles)>MAX_PROFILES:
                raise ValueError('Invalid saved feed-host list')
            for item in profiles:
                if not isinstance(item,dict):continue
                try:
                    host=validate_host(item['name'],item['url'],
                                       item.get('header_name',''),item.get('header_value',''))
                    self.profiles[host['name']]=host
                except (ValueError,KeyError,TypeError):continue
            selected=data.get('selected','')
            if selected in self.profiles or selected in (_ENV_KEY,_AG7SU_KEY,_MANUAL_KEY):
                self.selected=selected
            else:self.selected=_MANUAL_KEY
        except (ValueError,OSError,TypeError,UnicodeError):
            self._error='Could not read saved feed-host settings'

    def _save(self):
        if self.path is None:return
        self.path.parent.mkdir(parents=True,exist_ok=True)
        # Refuse a symlink destination and create the replacement with owner-
        # only permission. os.replace is atomic on the same filesystem.
        if self.path.is_symlink():raise ValueError('Refusing symlink feed-host settings')
        content=json.dumps({'version':1,'selected':self.selected,
                            'profiles':list(self.profiles.values())},
                           ensure_ascii=False,indent=2)+'\n'
        tmp=self.path.with_name(self.path.name+'.tmp-'+str(os.getpid()))
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as out:out.write(content)
            os.chmod(tmp,0o600)
            os.replace(tmp,self.path)
        finally:
            try:tmp.unlink(missing_ok=True)
            except OSError:pass

    @property
    def label(self):
        if self.selected==_MANUAL_KEY:return 'Manual / offline'
        if self.selected==_AG7SU_KEY:return _AG7SU_NAME
        if self.selected==_ENV_KEY:return 'Default configured feed'
        return self.selected

    def choices(self):
        items=[(_AG7SU_KEY,_AG7SU_NAME),(_MANUAL_KEY,'Manual / offline')]
        if os.getenv('RADIO_ARCADE_LIVE_FEED_URL',''):
            items.append((_ENV_KEY,'Default configured feed'))
        items.extend((name,name) for name in self.profiles)
        return items

    def selected_profile(self):
        if self.selected==_AG7SU_KEY:
            header,value=self._ag7su_auth()
            return dict(name=_AG7SU_NAME,url=_AG7SU_URL,
                        header_name=header,has_secret=bool(value))
        profile=self.profiles.get(self.selected)
        if not profile:return None
        return {'name':profile['name'],'url':profile['url'],
                'header_name':profile['header_name'],
                'has_secret':bool(profile['header_value'])}

    @staticmethod
    def _ag7su_auth():
        # Only the running client's environment is allowed to supply the
        # NetBird header secret. The static bundled profile contains no token.
        # Never borrow credentials from a different operator's feed URL.
        header=os.getenv(_AG7SU_HEADER_ENV,'').strip()
        value=os.getenv(_AG7SU_VALUE_ENV,'')
        configured_url=os.getenv('RADIO_ARCADE_LIVE_FEED_URL','').strip().rstrip('/')
        if not header and not value and configured_url in ('',_AG7SU_URL):
            header=os.getenv('RADIO_ARCADE_LIVE_FEED_AUTH_HEADER','').strip()
            value=os.getenv('RADIO_ARCADE_LIVE_FEED_AUTH_VALUE','')
        return header,value

    def _connect(self):
        if self._follower is not None:
            self._follower.close()
            self._follower=None
        self._error=None
        try:
            if self.selected==_ENV_KEY:
                from . import live_feed_client
                self._follower=live_feed_client.follower_from_env()
            elif self.selected==_AG7SU_KEY:
                header,value=self._ag7su_auth()
                self._follower=LiveFeedFollower(_AG7SU_URL,
                    headers=auth_headers(_AG7SU_URL,header,value))
            elif self.selected in self.profiles:
                p=self.profiles[self.selected]
                self._follower=LiveFeedFollower(p['url'],headers=auth_headers(
                    normalize_url(p['url']),p['header_name'],p['header_value']))
        except (ValueError,OSError):
            # Keep the saved selection, and allow the player to change it.
            self._error='Unable to connect to the selected feed configuration'

    def set_selected(self,name):
        if name not in (_MANUAL_KEY,_ENV_KEY,_AG7SU_KEY) and name not in self.profiles:
            raise ValueError('Unknown saved show host')
        if name==_ENV_KEY and not os.getenv('RADIO_ARCADE_LIVE_FEED_URL',''):
            raise ValueError('No default feed is configured')
        self.selected=name
        self._save()
        self._connect()

    def save_profile(self,name,url,header_name='',header_value='',*,original=None,keep_secret=False):
        if keep_secret and original in self.profiles and not header_value:
            previous=self.profiles[original]
            if previous['header_name']==str(header_name or '').strip() and \
               previous['url']==str(url).strip().rstrip('/'):
                header_value=previous['header_value']
        profile=validate_host(name,url,header_name,header_value)
        target=profile['name']
        if original is not None and original not in self.profiles:
            raise ValueError('Original host no longer exists')
        if target in self.profiles and target!=original:
            raise ValueError('A feed host with this name already exists')
        if original is None and len(self.profiles)>=MAX_PROFILES:
            raise ValueError('Too many saved feeds')
        if original is not None and target!=original:
            del self.profiles[original]
        self.profiles[target]=profile
        self.selected=target
        self._save()
        self._connect()

    def remove_profile(self,name):
        if name not in self.profiles:raise ValueError('Unknown saved show host')
        del self.profiles[name]
        if self.selected==name:self.selected=_MANUAL_KEY
        self._save()
        self._connect()

    def current(self):
        return self._follower.current() if self._follower else None

    def status(self):
        if self._error:return self._error
        return self._follower.status() if self._follower else None

    @property
    def connected(self):
        return bool(self._follower)

    def close(self):
        if self._follower:
            self._follower.close()
            self._follower=None


def selected_stream_url(hosts):
    """Only the selected show's link; never append the feed auth header."""
    from .live_landing import stream_href
    if hosts is None:return None
    selected=getattr(hosts,'selected',None)
    if selected=='':return None
    cue=hosts.current()
    url=stream_href(cue.get('stream_url')) if isinstance(cue,dict) else None
    if url:return url
    if selected==_AG7SU_KEY:return 'https://twitch.tv/tcarwash'
    if selected==_ENV_KEY and normalize_url(os.getenv('RADIO_ARCADE_LIVE_FEED_URL',''))==normalize_url(_AG7SU_URL):
        return 'https://twitch.tv/tcarwash'
    return None
