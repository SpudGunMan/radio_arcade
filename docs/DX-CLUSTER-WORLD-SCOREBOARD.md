# DX Cluster world scoreboard extension

**Status:** Implementation and integration contract available. The existing
DX-cluster *website backend* is not in this Radio Arcade checkout and was
**not modified or deployed**. Deploy the extension into that server or mount
its WSGI app behind the same DX Cluster HTTPS origin; game spotting
(`POST /api/spots`) remains untouched.

## Operator experience

There are now two strictly separate transports:

- **On RF:** Score gossip rotates through known `(player callsign, game ID)`
  bests in two-entry postcards. The current sender's own solo records rotate
  one-per-local-origin postcard. An uninterested reader never has to use the
  internet or enable website reporting. Gossip cursors survive restart.
- **On internet, manual only:** In the web High Scores dialog click
  **Share known bests to DX Cluster website** (confirmation required). The
  standalone desktop Scores view and Ragtime High Scores panel also offer
  **Report bests to DX Cluster**. Each report includes reporter callsign and
  the best records this client has heard, *with the original player callsign*.
  There is no automatic upload, retry, telemetry, game transcript, precise
  location, private hand data, or any new RF transmission.

A submitted score is a **community-reported claim**. Anyone can impersonate
callsigns in the current unsigned design; reporter count means how many
*different reporting callsign strings* submitted a record, **not proof or
validation**. Use server-side HTTPS, throttling and abuse moderation before
opening the endpoint publicly. Future cryptographic witnessing could extend
this without changing normal game RF.

## HTTP API (on existing DX Cluster host)

`POST https://<your-dx-cluster>/api/arcade/scores` accepts JSON:

```json
{
  "format": 1,
  "scoring_version": 2,
  "reporter": "AG7SU",
  "scores": [
    {"player": "AG7SU", "game_id": 19, "score": 650, "source": "witnessed"},
    {"player": "N0AAA", "game_id": 19, "score": 850, "source": "gossip"}
  ]
}
```

`reporter` identifies the uploading station. `player` is the **original
score owner's callsign**, not the RF relay or internet reporter. A separate
report of the same `player + game` is merged by highest score (per reporter,
then globally). Repeated uploads are idempotent. Each request can contain up
to 128 claims (32 KiB max). Clients automatically divide a larger locally
heard scoreboard into successive bounded HTTP batches; this does not change
RF payloads or RF scheduling. The server accepts best-run v2 scoring only
(0–1,000 points); legacy cumulative-career totals aren't comparable.

Response: `{"ok":true,"reporter":"AG7SU","accepted":2,"received":2,"unverified":true}`.

Read-only URLs:

- `GET /api/arcade/leaderboard?game_id=19` returns scores plus count of
  distinct reporters. Optional `limit` (1–500).
- `GET /arcade/scoreboard` is a small responsive HTML world leaderboard.

## Deploying into the existing DX Cluster

The extension lives in `radio_arcade/dx_world_scores.py`. Its
`make_scoreboard_app(WorldScoreboard('/path/to/data.sqlite3'))` returns a
standard WSGI app. Mount its three paths in your existing server, or run it
locally as a sidecar using the same domain and reverse proxy:

```sh
python3 -m radio_arcade.dx_world_scores \
  --db /var/lib/dx-cluster/arcade-world.sqlite3 \
  --bind 127.0.0.1 --port 8776
```

Route `/api/arcade/scores`, `/api/arcade/leaderboard`, and
`/arcade/scoreboard` to port 8776 through the **existing DX Cluster HTTPS
site**. Leave `/api/spots` routed to the original DX-cluster service. The
sample WSGI server is a reference implementation; use a production WSGI
runner, HTTPS reverse proxy, rate limits and reasonable retention in public
operation. Never expose its dev port directly to the internet.

In Radio Arcade, set the existing **DX Cluster URL** to the HTTPS base URL.
Uploads are explicit, disabled in effect until you choose the button. The
client rejects cleartext HTTP except loopback and does not silently change
the cluster URL or enable website uploads.

## Tests

`tests/test_gossip_rotation.py` tests RF rotation, tiny wire payloads, legacy
compatibility, restart durability, and a two-hop propagation path with low
ranked solo scores. `tests/test_dx_world_scores.py` tests original callsign
retention, server validation, monotonic bests, duplicate reporters,
endpoints, HTML safety, HTTPS enforcement and explicit opt-in HTTP calls.
