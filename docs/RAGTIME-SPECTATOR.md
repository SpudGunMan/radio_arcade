# Ragtime spectator mode (radio receive-only)

Ragtime's Radio Arcade plugin offers **Watch game · read-only** when it
overhears a third party's Radio Arcade v6 INVITE or ACCEPT on the public
Ragtime App 1 broadcast channel.

## Not a player invitation

A spectator card explicitly names the inviter and invitee, uses the caption
**OVERHEARD · NOT YOUR INVITE**, and has only a Watch button. Genuine
invitations *to this station* retain their original **Accept invitation**
card and workflow. Acceptance or cancellation updates the same spectator
card rather than creating another chat message. An ACCEPT without its
original INVITE can also offer observation.

Clicking Watch opens a separate `watch:<session-id>` native tab labelled
**SPECTATOR · READ ONLY**. The tab displays observed game state, the
participating stations, turns and revision, and (for supported native
games) the live board. The only tab button is Return to Arcade.

The observer uses a **separate ArcadeService instance and SQLite store**
with `observer_mode=True`, `tx_enabled=False` and an independent
`PassiveTransport` whose send method always refuses. The active player's
session registry and transmit paths are never used for spectator actions.
The observer does not ACK, join, send chat, transmit moves, or
automatically request state. Even unsolicited, malformed, or operator-
attempted spectator actions cannot key a radio via this transport.

## Overhearing and recovery

Only complete, validated, attributed Ragtime *broadcast* App 1 records
are considered. A packet's Radio Arcade source must match the sender in
Ragtime's outer App record. Private Ragtime session traffic is excluded.
Matching session ID, game ID and invitation participants are required to
update the card; only authoritative game state from the original inviter
is accepted for spectator replay.

Invitations are lightweight discovery offers, not auto-created games.
The plugin buffers a bounded recent start/snapshot/commit stream so
clicking Watch shortly after game start can recover the board locally.
After opt-in, it replays new broadcast COMMITs using the existing
observer rules. Nothing is transmitted to seek missing state.

If no authoritative START or SNAPSHOT was overheard, the tab explicitly
says **Waiting for overheard game state**. A missed move may leave the
table stale; the plugin does *not* silently transmit a SYNC_REQUEST.
Non-broadcast games, or games whose later traffic changes to a private
Ragtime session, may not be completely observable.

Discovery records are session-local, capped and expire if unwatched.
Observed game state is kept separate from normal player tables.

## Verification

    PYTHONPATH=integrations/ragtime:. python3 -m unittest tests.test_ragtime_spectator -v
    PYTHONPATH=integrations/ragtime:. python3 -m unittest tests.test_observer tests.test_ragtime_integration tests.test_ragtime_native_tabs -q
    python3 scripts/sync_ragtime_plugin.py --check

The fake-Ragtime tests cover a real card click, live board after START,
an authoritative COMMIT, missed INVITE, cancellation, spoofed sources,
non-broadcast traffic, stale cards, denied actions, and **zero outbound
radio frames**.
