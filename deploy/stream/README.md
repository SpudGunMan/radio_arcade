# Continuous North America 7.110 MHz Twitch broadcast

`north-america-east-west-7110.yaml` is the production-ready, **receive-only**
profile for the Ragtime/Radio Arcade stream. It uses 7,110 kHz USB, a 3 kHz
passband, and 20-minute KiwiSDR visits. It restricts eligible approved KiwiSDRs
to `north-america-east` and `north-america-west`; `round-robin` spreads visits
across eligible receivers, but does **not** guarantee strict East/West
alternation. The underlying director applies permission/cooldown policies,
audio-health checks, and recovers when receivers are temporarily unavailable.

The stream remains on Twitch until stopped; every 24 hours the encoder plans
a rollover with a short offline interval. The public show feed is independent
and stays online when a game is not running.

This profile intentionally has **no stream key, NetBird PIN, or header token**.
Supply those through the stream's untracked `.env` file and never commit them.
The receiver directory's approval entries are separate from this profile.

## Usage with the existing `ragtime_stream` container

```sh
# Copy into the already-mounted /config directory:
cp deploy/stream/north-america-east-west-7110.yaml \
  /storage5/dev/ragtime_stream/config/north-america-east-west-7110.yaml

# Launch the existing stream process, using the Twitch settings in .env:
docker compose --env-file /storage5/dev/ragtime_stream/.env \
  -f /storage5/dev/ragtime_stream/compose.yaml exec -d -T radio \
  /opt/stream.sh --config /config/north-america-east-west-7110.yaml
```

For persistent automatic restart, mount `scripts/stream-session-supervisor.sh`
at `/opt/stream-session-supervisor.sh` and launch it **after** Ragtime/SDR audio
initialization from the desktop entry script:

```sh
/opt/stream-session-supervisor.sh /config/north-america-east-west-7110.yaml \
  > /state/arcade/stream-supervisor.log 2>&1 &
```

The profile parser needs PyYAML in the container Python environment. On hosts
using the previously built `radio-stream:ragtime-spotting` image, its persistent
`/state/arcade/stream-python-deps` directory can contain PyYAML 6.0.2 (and be
added to `PYTHONPATH` in `/opt/stream.sh`). Future images may instead bundle
PyYAML at build time. The `/config/global-7110.yaml` profile stays untouched.
