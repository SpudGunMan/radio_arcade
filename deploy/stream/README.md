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

## Important: separate PulseAudio / PipeWire servers

The production container uses two separate audio graphs: the primary
PulseAudio at `unix:/run/radio/pulse/native` provides `rx_audio` (the SDR
sink and Twitch encoder input), while Ragtime/Ear uses its own PipeWire at
`/run/radio/ear-runtime/pulse/native`. When the stream supervisor is
launched from `launch-stream.sh`, it inherits Ragtime's PipeWire environment
unless explicitly corrected. **That causes every SDR to fail with**
`[PulseAudio outdev] Stream failed` / `Could not write header`, even when
Kiwi connections successfully deliver PCM samples.

`scripts/stream-session-supervisor.sh` therefore resets `PULSE_SERVER`,
`PULSE_SINK`, and `PULSE_SOURCE` for itself and all receiver/encoder children.
The production `launch-stream.sh` also passes those values explicitly as a
second line of defense. Keep the two audio servers independent—do not change
Data2G or Ragtime's PipeWire settings. Diagnosis:

```sh
# Primary PulseAudio MUST contain rx_audio:
PULSE_SERVER=unix:/run/radio/pulse/native pactl list short sinks
# Private PipeWire contains d2g_rx, NOT rx_audio:
PULSE_SERVER=unix:/run/radio/ear-runtime/pulse/native pactl list short sinks
# Current audio samples should update the heartbeat at least once a second:
stat /run/radio/kiwi-audio-heartbeat
```

For a reproducible production smoke test, run an authorized receiver through
`kiwi-once.py` to the same FFmpeg/PulseAudio path, then check that
`/run/radio/tuning-status.json` reports an active receiver and a fresh
`/run/radio/kiwi-audio-heartbeat`. Never treat encoder-alive alone as
receiver-audio-alive. A fresh audio heartbeat and signal energy on
`rx_audio.monitor` are independent evidence that real audio flows.
