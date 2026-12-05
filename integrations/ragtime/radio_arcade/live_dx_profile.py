"""Optional local convenience preference; a grid is NEVER inferred or fetched.

Nothing is stored until the player explicitly opts to remember a grid. The
2-byte packed grid is transmitted only by an explicit DX Check-In action.
"""
from __future__ import annotations
from pathlib import Path
import os
import re

from .live_dx import normalize_grid


def grid_path(engine):
    callsign=re.sub(r'[^A-Z0-9-]','_',engine.callsign.upper())
    return Path(engine.store.path).parent / ('live-dx-grid-'+callsign+'.txt')


def station_grid(locator):
    """Coarse square of a valid operator-entered Maidenhead locator."""
    value=str(locator or '').strip().upper()
    if not re.fullmatch(r'[A-R]{2}[0-9]{2}(?:[A-X]{2}(?:[0-9]{2})?)?',value):
        return ''
    return value[:4]


def remembered_grid(engine):
    provider=getattr(engine,'station_locator',None)
    grid=station_grid(provider() if callable(provider) else provider)
    if grid:return grid
    try:
        path=grid_path(engine)
        if path.stat().st_size>16:return ''
        return normalize_grid(path.read_text(encoding='ascii'))
    except (ValueError,OSError,UnicodeError):return ''


def save_grid(engine,grid):
    """Save only after explicit consent; never create a global location file."""
    grid=normalize_grid(grid)
    path=grid_path(engine)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    fd=os.open(temp,os.O_CREAT|os.O_WRONLY|os.O_TRUNC,0o600)
    try:
        with os.fdopen(fd,'w',encoding='ascii') as file:file.write(grid+'\n')
        os.replace(temp,path)
    finally:
        try:temp.unlink(missing_ok=True)
        except OSError:pass


def clear_grid(engine):
    try:grid_path(engine).unlink(missing_ok=True)
    except OSError:pass
