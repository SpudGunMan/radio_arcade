"""Opt-in receive-path diagnostics; never logs RF payload, credentials, or TX data."""
from __future__ import annotations

import datetime
import json
import os
import sys


def enabled():
    return bool(os.getenv('RADIO_ARCADE_RX_TRACE_FILE') or os.getenv('RADIO_ARCADE_RX_TRACE') == '1')


def trace(stage, **fields):
    if not enabled():
        return
    record = {'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
              'stage': stage}
    for key in ('group', 'callsign', 'code', 'reason', 'receiver', 'band'):
        if key in fields:
            record[key] = str(fields[key])[:120]
    line = 'Arcade RX ' + json.dumps(record, sort_keys=True) + '\n'
    target = os.getenv('RADIO_ARCADE_RX_TRACE_FILE', '').strip()
    try:
        if target:
            # Explicitly opt-in to a persistent local log. No raw frames or answers.
            with open(target, 'a', encoding='utf-8') as output:
                output.write(line)
        else:
            sys.stderr.write(line)
    except OSError:
        # Diagnostics must never cause packet loss or terminate the plugin.
        pass
