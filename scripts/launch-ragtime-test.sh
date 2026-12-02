#!/usr/bin/env bash
# Debian-native Ragtime + Radio Arcade's *current* plugin in a fake-air bench.
# No hardware and no real data2g-host or rig connection is involved.
set -euo pipefail
build=/opt/ragtime-build
binary="$build/app/ragtime"
fake="$build/tests/ragtime_fake_air"
config=/home/dev/.local/share/ragtime/arcade-test.conf
mkdir -p "$(dirname "$config")"
# Isolated local test station. Persist changes made through Ragtime's UI.
if [[ ! -e "$config" ]]; then
  cat > "$config" <<'RAGTIME_CONFIG'
[Station]
Callsign=AG7SU
Locator=CN85
[Connection]
Host=127.0.0.1
KissPort=8100
CommandPort=8300
RAGTIME_CONFIG
fi

# Build inside the image so the wxWidgets and glibc ABI match the container,
# unlike Ubuntu 26.04's host executable. The named build volume survives
# container restarts; source edits are bound in read-only.
if [[ ! -x "$binary" || ! -x "$fake" || /ragtime/CMakeLists.txt -nt "$build/build.ninja" ]]; then
  echo '[Ragtime] Configuring Debian-native build (first launch only)...'
  cmake -S /ragtime -B "$build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DRAGTIME_TESTS=ON -DRAGTIME_HAMLIB=OFF -DRAGTIME_PIPEWIRE=OFF \
    -DRAGTIME_BUILD_SOTTO=OFF -DRAGTIME_RNNOISE=OFF -DRAGTIME_HEIF=OFF \
    -DRAGTIME_WERROR=OFF
fi
# Rebuild after Ragtime source edits; incremental builds are fast.
cmake --build "$build" --target ragtime ragtime_fake_air -j "${RAGTIME_TEST_BUILD_JOBS:-4}"

# fake_air has the default Data2G-compatible host on 127.0.0.1:8100/8300.
# It also runs simulated stations so lobby, chatting and invites can be tried.
echo '[Ragtime] Starting local fake-air simulator (no RF).'
"$fake" > /tmp/arcade-ragtime-fake-air.log 2>&1 &
fake_pid=$!
trap 'kill "$fake_pid" 2>/dev/null || true' EXIT
sleep 0.6
if ! kill -0 "$fake_pid" 2>/dev/null; then
  echo '[Ragtime] Fake air exited unexpectedly:'
  tail -25 /tmp/arcade-ragtime-fake-air.log || true
  exit 1
fi

echo '[Ragtime] Starting two simulated stations, both with live Arcade plugin.'
peer_config=/home/dev/.local/share/ragtime/arcade-peer.conf
if [[ ! -e "$peer_config" ]]; then
  cat > "$peer_config" <<'RAGTIME_PEER'
[Station]
Callsign=N0AAA
Locator=CN85
[Connection]
Host=127.0.0.1
KissPort=8110
CommandPort=8310
RAGTIME_PEER
fi
"$binary" --config "$peer_config" --plugin /workspace/integrations/ragtime > /tmp/arcade-ragtime-peer.log 2>&1 &
peer_pid=$!
trap 'kill "$fake_pid" "$peer_pid" 2>/dev/null || true' EXIT
# Both GTK windows share the noVNC display, so use two named, separately
# configured stations for actual invite/accept/turn testing. Keep each visible.
(
  for attempt in {1..80}; do
    if wmctrl -l | grep -q 'Ragtime · AG7SU' &&
       wmctrl -l | grep -q 'Ragtime · N0AAA'; then
      wmctrl -r 'Ragtime · AG7SU' -e 0,0,25,710,800 || true
      wmctrl -r 'Ragtime · N0AAA' -e 0,710,25,710,800 || true
      exit 0
    fi
    sleep 0.2
  done
) &
echo '[Ragtime] AG7SU connects to fake air A; N0AAA connects to fake air B.'
"$binary" --config "$config" --plugin /workspace/integrations/ragtime
