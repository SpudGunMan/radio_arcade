"""Public spectator PIN formatting without Qt dependencies.

Native Ragtime tabs and browser-only users must never import PySide6 just to
show a viewer PIN. This does not manage or validate any NetBird credentials.
"""
from __future__ import annotations
import os

NETBIRD_PIN_ENV='RADIO_ARCADE_LIVE_NETBIRD_PIN'


def configured_netbird_pin(value=None):
    """Only an operator-specified numeric *viewer* PIN may be displayed."""
    value=os.getenv(NETBIRD_PIN_ENV,'') if value is None else value
    value=str(value).strip()
    if not value:return None
    if not value.isascii() or not value.isdecimal() or not 4<=len(value)<=12:
        raise ValueError('NetBird viewer PIN must be 4–12 ASCII digits')
    return value
