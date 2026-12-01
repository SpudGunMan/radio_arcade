#!/usr/bin/env bash
# Radio Arcade VNC authentication uses the original protected noVNC password file.
set -euo pipefail

# x11vnc can stall in its select loop with Docker's huge default NOFILE limit.
soft_limit=$(ulimit -Sn)
if [[ "$soft_limit" == unlimited ]] || (( soft_limit > 8192 )); then
    ulimit -Sn 8192
fi

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/desktop-runtime-$(id -u)}"
mkdir -p "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
for value in "$SCREEN_WIDTH" "$SCREEN_HEIGHT" "$SCREEN_DEPTH"; do
    [[ "$value" =~ ^[1-9][0-9]*$ ]] || { echo "Invalid screen dimension/depth: $value" >&2; exit 2; }
done
pids=()
cleanup() {
    trap - EXIT TERM INT
    if (("${#pids[@]}")); then
        kill "${pids[@]}" 2>/dev/null || true
        wait "${pids[@]}" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 0' TERM INT

Xvfb "$DISPLAY" -screen 0 "${SCREEN_WIDTH}x${SCREEN_HEIGHT}x${SCREEN_DEPTH}" -nolisten tcp -ac &
xpid=$!; pids+=("$xpid")
ready=0
for _ in {1..100}; do
    if xdpyinfo -display "$DISPLAY" >/dev/null 2>&1; then ready=1; break; fi
    kill -0 "$xpid" 2>/dev/null || break
    sleep .1
done
((ready)) || { echo "Xvfb did not start" >&2; exit 1; }

openbox --sm-disable & wmpid=$!; pids+=("$wmpid")
# Native VNC stays on container loopback. Only the browser gateway is published.
[[ -r "${VNC_PASSWORD_FILE:-}" ]] || { echo "Missing readable VNC password file" >&2; exit 3; }
x11vnc -display "$DISPLAY" -forever -shared -rfbauth "$VNC_PASSWORD_FILE" -listen 127.0.0.1 -rfbport 5900 -noxdamage -quiet &
vpid=$!; pids+=("$vpid")
ready=0
for _ in {1..100}; do
    if (echo >/dev/tcp/127.0.0.1/5900) 2>/dev/null; then ready=1; break; fi
    kill -0 "$vpid" 2>/dev/null || break
    sleep .1
done
((ready)) || { echo "VNC did not start" >&2; exit 1; }

websockify --web /usr/share/novnc 0.0.0.0:6080 127.0.0.1:5900 &
webpid=$!; pids+=("$webpid")
echo "Desktop available on container port 6080 (VNC password authentication enabled)"
if [[ -n "${APP_COMMAND:-}" ]]; then
    (
        cd "$APP_DIR" || exit 1
        echo "Launching: $APP_COMMAND"
        rc=0
        bash -c "$APP_COMMAND" || rc=$?
        echo "Application exited ($rc); desktop remains available. Restart the service to relaunch."
    ) &
    pids+=("$!")
fi

# Desktop infrastructure failures trigger container failure; app exits do not.
wait -n "$xpid" "$wmpid" "$vpid" "$webpid" || true
echo "Desktop service exited unexpectedly" >&2
exit 1
