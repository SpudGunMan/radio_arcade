"""Radio Arcade Live host timing presets; no RF or receiver-side effects.

A game *round* is one question/open answer window. A party event may contain
many game rounds and game/band votes. The global preset keeps each question
open for 24 hours; it does not silently end the entire event in 24 hours.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class TimingPreset:
    key: str
    label: str
    round_minutes: int
    vote_minutes: int
    reveal_seconds: int
    description: str


PRESETS = {
    'local': TimingPreset('local','Local Sprint',3,1,15,
        'Single SDR; players are present together. Fast questions and transitions.'),
    'regional': TimingPreset('regional','Regional Relay',30,8,60,
        'Give the SDR rotator time to visit the stations nearest each player.'),
    'global': TimingPreset('global','Global Daily',1440,20,90,
        'Each question stays open 24 hours; voting uses regional-style windows.'),
}
DEFAULT_PRESET = 'regional'
LEGACY_TIMING = dict(round_minutes=60,vote_minutes=10,reveal_seconds=90)


def resolve_timing(preset=None,*,round_minutes=None,vote_minutes=None,reveal_seconds=None):
    """Use preset defaults, then explicit optional edits; preserve legacy API.

    `preset=None` preserves old 60m/10m/90s behavior for programmatic callers.
    Return values are validated by the existing live host before persistence.
    """
    if preset in (None,'custom'):
        values=dict(LEGACY_TIMING)
    elif preset in PRESETS:
        row=PRESETS[preset]
        values=dict(round_minutes=row.round_minutes,vote_minutes=row.vote_minutes,
                    reveal_seconds=row.reveal_seconds)
    else:
        raise ValueError('Unknown Arcade Live timing preset')
    for key,explicit in (('round_minutes',round_minutes),('vote_minutes',vote_minutes),
                         ('reveal_seconds',reveal_seconds)):
        if explicit is not None:
            if type(explicit) is not int:
                raise ValueError(f'{key} must be an integer')
            values[key]=explicit
    return values


def preset_options():
    """Compact labels for both the Qt desktop and native Ragtime controls."""
    return [(p.key,f'{p.label} · {p.round_minutes}m rounds / '
            f'{p.vote_minutes}m votes / {p.reveal_seconds}s reveal')
            for p in PRESETS.values()]
