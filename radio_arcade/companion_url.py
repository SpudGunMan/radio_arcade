"""Pure-stdlib URL check shared by the plugin and packaged companion."""
from __future__ import annotations
from urllib.parse import urlsplit


def local_game_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) < 32 or c == '\\' for c in value):
        raise ValueError('Invalid local game URL')
    url = urlsplit(value)
    try:port = url.port
    except ValueError as exc:raise ValueError('Invalid local game port') from exc
    if (url.scheme != 'http' or url.hostname not in ('127.0.0.1', 'localhost', '::1')
            or not port or url.username or url.password or url.fragment):
        raise ValueError('Radio Arcade only accepts its local game server URL')
    return value
