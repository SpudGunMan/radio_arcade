"""Persistent Arcade Live public read-only website, independent of demos/SDR.

Run with RADIO_ARCADE_LIVE_FEED_ENABLED=1 and RADIO_ARCADE_LIVE_DB set to
an event DB shared with an authorized Arcade Live host. Standby works with a
new empty DB. The website never fabricates or hosts an event or transmits RF.
"""
from __future__ import annotations
import os
import signal
import threading
import time
from pathlib import Path

from .live_games import LiveGames
from .live_feed_http import start_from_env
from .live_receivers import read_status


def current_receiver(path, max_age=0):
    """Reject an expired relay heartbeat; ordinary local status is unchanged."""
    if max_age:
        try:
            if not 0 <= time.time()-Path(path).stat().st_mtime <= max_age:
                return {}
        except OSError:
            return {}
    return read_status(path)

def main():
    if os.environ.get('RADIO_ARCADE_LIVE_FEED_ENABLED','').lower() not in ('1','yes','on','true'):
        raise SystemExit('RADIO_ARCADE_LIVE_FEED_ENABLED must be enabled for the site service')
    db=Path(os.environ.get('RADIO_ARCADE_LIVE_DB','/data/arcade-live.sqlite3'))
    if not db.parent.is_dir():
        raise SystemExit('Live site database directory does not exist: '+str(db.parent))
    games=LiveGames(db)
    status=os.environ.get('RADIO_ARCADE_RECEIVER_STATUS_FILE','/run/radio/tuning-status.json')
    max_age=float(os.environ.get('RADIO_ARCADE_RECEIVER_STATUS_MAX_AGE','0'))
    done=threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:done.set())
    server=None
    try:
        server=start_from_env(lambda:games.snapshot(include_records=True),lambda:current_receiver(status,max_age))
        if server is None:raise RuntimeError('Read-only feed disabled')
        print(f'Radio Arcade Live website serving {server.address[0]}:{server.address[1]} '
              f'from persistent host DB: {db}',flush=True)
        done.wait()
    finally:
        if server:server.close()
        games.close()


if __name__=='__main__':
    main()
