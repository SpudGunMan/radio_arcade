#!/usr/bin/env bash
# One stream session per container. Start after Ragtime, PipeWire and Data2G.
# A failed SDR or encoder session is retried without restarting the desktop.
set -uo pipefail
# This process is started inside Ragtime's second, private PipeWire session.
# Kiwi playback must instead target the primary PulseAudio instance that
# owns rx_audio; otherwise every healthy SDR is marked failed at FFmpeg init.
# Do not inherit PULSE_SERVER/PULSE_SINK from the Ragtime launcher.
export PULSE_SERVER=unix:/run/radio/pulse/native
export PULSE_SINK=rx_audio
export PULSE_SOURCE=rx_audio.monitor
profile="${1:?usage: stream-session-supervisor.sh /config/profile.yaml}"
if [[ ! -r "$profile" ]]; then
  echo "Arcade stream profile unavailable: $profile" >&2
  exit 2
fi
child=''
stop_stream() {
  trap - INT TERM
  if [[ -n "$child" ]]; then
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" 2>/dev/null || true
  fi
  exit 0
}
trap stop_stream INT TERM
while true; do
  echo "Starting Arcade stream profile: $profile"
  /opt/stream.sh --config "$profile" &
  child=$!
  wait "$child" || true
  child=''
  echo 'Arcade stream stopped; retrying in 30 seconds' >&2
  sleep 30 &
  child=$!
  wait "$child" || true
  child=''
done
