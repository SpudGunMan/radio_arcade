#!/usr/bin/env python3
"""Two Ragtime stations + two Radio Arcade plugin windows on fake air only.

Starts three independent process groups (one fake-air backend, two Ragtimes).
Each Ragtime starts its own Radio Arcade App 1 child process, whose Qt game
window opens automatically for this bench. No Data2G binaries, rig, sound card,
KISS hardware, or remote radio host are ever launched.

Commands:
    python3 scripts/ragtime_two_station.py start
    python3 scripts/ragtime_two_station.py status
    python3 scripts/ragtime_two_station.py stop
    python3 scripts/ragtime_two_station.py start --headless --smoke-seconds 10
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import subprocess
import sys
import time

ARCADE = Path(__file__).resolve().parents[1]
DEFAULT_RAGTIME = ARCADE.parent / "ragtime"
DEFAULT_STATE = Path.home() / ".local" / "state" / "radio-arcade" / "ragtime-two-station"
DEFAULT_OFFSET = 400  # independent of the existing PixelQSO fake-air bench


def ports(offset: int) -> tuple[int, int, int, int]:
    return (8100 + offset, 8300 + offset, 8110 + offset, 8310 + offset)
CALL_RE = re.compile(r"^[A-Z0-9/-]{1,10}$")


@contextmanager
def locked(state_dir: Path):
    state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(state_dir, 0o700)
    with (state_dir / ".lock").open("a+") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)


def pid_birth(pid: int) -> int | None:
    """Linux /proc starttime prevents a reused PID being mistaken for ours."""
    try:
        tail = Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()
        return int(tail[19])
    except (OSError, IndexError, ValueError):
        return None


def alive(item: dict) -> bool:
    return pid_birth(int(item["pid"])) == item.get("birth")


def read_state(directory: Path) -> dict | None:
    path = directory / "run.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def save_state(directory: Path, data: dict):
    p = directory / "run.json"
    tmp = directory / "run.json.tmp"
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(p)


def stop_state(directory: Path, data: dict, *, verbose=True):
    items = list(data.get("processes", []))
    # Quit Ragtime and its child plugins first, then the fake-air backend.
    for item in reversed(items):
        if not alive(item):
            continue
        pid = item["pid"]
        if os.getpgid(pid) != pid:  # only process groups we created
            continue
        if verbose:
            print("Stopping", item["name"], "(PID", pid, ")")
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    until = time.monotonic() + 5
    while time.monotonic() < until and any(alive(x) for x in items):
        time.sleep(0.1)
    for item in reversed(items):
        if not alive(item):
            continue
        pid = item["pid"]
        try:
            if os.getpgid(pid) == pid:
                os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    (directory / "run.json").unlink(missing_ok=True)


def spawn(name: str, command: list[str], directory: Path, env: dict, data: dict):
    logs = directory / "logs"
    logs.mkdir(exist_ok=True)
    path = logs / (name + ".log")
    with path.open("ab", buffering=0) as output:
        proc = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                stdout=output, stderr=subprocess.STDOUT,
                                cwd=directory, env=env, start_new_session=True,
                                close_fds=True)
    birth = pid_birth(proc.pid)
    if birth is None:
        raise RuntimeError(f"{name} exited before its PID could be inspected. See {path}")
    item = {"name": name, "pid": proc.pid, "birth": birth,
            "command": command, "log": str(path)}
    data["processes"].append(item)
    save_state(directory, data)
    return item


def port_is_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.15):
            return True
    except OSError:
        return False


def wait_fake_air(data: dict, selected_ports: tuple[int, int, int, int], seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if all(port_is_open(port) for port in selected_ports):
            return
        if not alive(next(p for p in data["processes"] if p["name"] == "fake-air")):
            raise RuntimeError("Fake air stopped unexpectedly. See logs/fake-air.log")
        time.sleep(0.1)
    raise RuntimeError("Fake-air ports " + str(selected_ports) + " did not open in time")


def configure_graphics(env: dict, headless: bool, directory: Path, data: dict):
    if headless:
        xserver = shutil_which("Xvfb")
        if not xserver:
            raise RuntimeError("Install Xvfb to use --headless")
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("XAUTHORITY", None)
        env["QT_QPA_PLATFORM"] = "xcb"
        env["GDK_BACKEND"] = "x11"
        for _ in range(16):
            display = 1500 + secrets.randbelow(5000)
            if Path("/tmp/.X11-unix/X" + str(display)).exists():
                continue
            env["DISPLAY"] = ":" + str(display)
            item = spawn("xvfb", [xserver, env["DISPLAY"], "-screen", "0",
                                  "2600x1450x24", "-nolisten", "tcp", "-noreset"],
                         directory, env, data)
            end = time.monotonic() + 3
            while time.monotonic() < end:
                if Path("/tmp/.X11-unix/X" + str(display)).exists():
                    return
                if not alive(item):
                    break
                time.sleep(0.1)
            raise RuntimeError("Xvfb could not create display " + env["DISPLAY"])
        raise RuntimeError("No free Xvfb display found")
    runtime = Path(env.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    env.setdefault("XDG_RUNTIME_DIR", str(runtime))
    # Prefer the user's local Xwayland session for the mock: the Qt and
    # wxWidgets windows can then be tiled together without touching native
    # Wayland windows from the user's other projects.
    auths = sorted(runtime.glob(".mutter-Xwaylandauth.*"), key=lambda p: p.stat().st_mtime,
                   reverse=True) if runtime.is_dir() else []
    if not env.get("DISPLAY") and auths and (runtime / "wayland-0").exists():
        env["DISPLAY"] = ":0"
        env["XAUTHORITY"] = str(auths[0])
    elif not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        if (runtime / "wayland-0").exists():
            env["WAYLAND_DISPLAY"] = "wayland-0"
        else:
            raise RuntimeError("No desktop display detected. Use --headless or run from a graphical terminal.")
    if env.get("DISPLAY"):
        if not env.get("XAUTHORITY") and auths:
            env["XAUTHORITY"] = str(auths[0])
        env["QT_QPA_PLATFORM"] = "xcb"
        env["GDK_BACKEND"] = "x11"
        env.pop("WAYLAND_DISPLAY", None)
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", "unix:path=" + str(runtime / "bus"))


def shutil_which(cmd: str):
    from shutil import which
    return which(cmd)


def write_config(path: Path, call: str, kiss: int, command: int):
    # Ragtime's wxFileConfig accepts this INI-style layout.
    # Rigs/serial devices are explicitly disabled; only localhost fake air.
    if path.exists():
        return
    path.write_text(
        "[Station]\nCallsign=" + call + "\nLocator=CN85pm\n"
        "[Connection]\nHost=127.0.0.1\nKissPort=" + str(kiss) +
        "\nCommandPort=" + str(command) + "\n"
        "[Radio]\nSource=none\n"
        "[Gearshift]\nWidth=3\nPath=0\nAuto=0\nMode=w48-qpsk-r1/2\n"
        "[Hamlib]\nKeyRig=0\n"
        "[Broadcast]\nAnswerRollCalls=0\n",
        encoding="utf-8")
    os.chmod(path, 0o600)


def ensure_mock_fast_mode(path: Path):
    """Upgrade an old bench config with no chosen mode, but preserve choices."""
    text = path.read_text(encoding="utf-8")
    # Refuse to rewrite a file that is no longer an isolated no-radio config.
    if not all(token in text for token in ("Host=127.0.0.1", "Source=none", "KeyRig=0")):
        return
    if "[Gearshift]" not in text:
        text += "\n[Gearshift]\nWidth=3\nPath=0\nAuto=0\nMode=w48-qpsk-r1/2\n"
    elif re.search(r"(?m)^Mode=[ \t]*$", text):
        text = re.sub(r"(?m)^Mode=[ \t]*$", "Mode=w48-qpsk-r1/2", text, count=1)
    else:
        return
    path.write_text(text, encoding="utf-8")
    os.chmod(path, 0o600)


def install_plugin(directory: Path, ragtime: Path):
    plugin_root = directory / "plugins"
    command = [sys.executable, str(ARCADE / "integrations/ragtime/install.py"),
               "--ragtime", str(ragtime), "--to", str(plugin_root)]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
    folder = plugin_root / "radio-arcade"
    manifest = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    if manifest.get("api") != 1 or manifest.get("app") != 1:
        raise RuntimeError("Installed plugin must use Ragtime API 1, App 1")
    return folder


def tile_windows(env: dict, data: dict) -> int:
    """Best-effort four-window 2x2 arrangement on an X11 desktop.

    Only windows belonging to this mock's Ragtime PIDs or labeled with its
    specific Radio Arcade callsigns are moved. Other benches stay untouched.
    """
    if not env.get("DISPLAY") or not shutil_which("wmctrl"):
        return 0
    try:
        windows = subprocess.check_output(["wmctrl", "-lp"], env=env, text=True,
                                          stderr=subprocess.DEVNULL, timeout=3).splitlines()
        root = subprocess.check_output(["xwininfo", "-root"], env=env, text=True,
                                       stderr=subprocess.DEVNULL, timeout=3)
        width = int(re.search(r"Width:\s*(\d+)", root).group(1))
        height = int(re.search(r"Height:\s*(\d+)", root).group(1))
    except (subprocess.SubprocessError, ValueError, AttributeError, OSError):
        return 0
    pids = {p["name"]: p["pid"] for p in data["processes"]}
    calls = data["calls"]
    wanted = (("ragtime-a", "Ragtime · " + calls[0], pids["ragtime-a"]),
              ("ragtime-b", "Ragtime · " + calls[1], pids["ragtime-b"]),
              ("arcade-a", "Radio Arcade · " + calls[0] + " · Ragtime", None),
              ("arcade-b", "Radio Arcade · " + calls[1] + " · Ragtime", None))
    found = {}
    for line in windows:
        cols = line.split(None, 4)
        if len(cols) != 5:
            continue
        wid, _, pid, _, title = cols
        for name, expected, required_pid in wanted:
            if title == expected and (required_pid is None or str(required_pid) == pid):
                found[name] = wid
    box_width = max(360, width // 2 - 16)
    box_height = (max(400, height - 72) if data.get("native_tabs")
                  else max(400, height // 2 - 55))
    for name, wid in found.items():
        col = 1 if name.endswith("-b") else 0
        row = 1 if name.startswith("arcade-") and not data.get("native_tabs") else 0
        x = col * (width // 2) + 8
        y = row * (height // 2) + 27
        subprocess.run(["wmctrl", "-ir", wid, "-b", "remove,maximized_vert,maximized_horz"],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
        subprocess.run(["wmctrl", "-ir", wid, "-e", f"0,{x},{y},{box_width},{box_height}"],
                       env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    return len(found)


def start(args):
    directory = args.state_dir.expanduser().resolve()
    ragtime = args.ragtime.expanduser().resolve()
    build_dir = args.build_dir.expanduser().resolve() if args.build_dir else ragtime / "build"
    fake_binary = build_dir / "tests/ragtime_fake_air"
    app_binary = build_dir / "app/ragtime"
    if not fake_binary.is_file() or not app_binary.is_file():
        raise RuntimeError("Build Ragtime first (including tests/ragtime_fake_air): " + str(ragtime))
    calls = (args.call_a.upper(), args.call_b.upper())
    if any(not CALL_RE.fullmatch(c) for c in calls) or calls[0] == calls[1]:
        raise ValueError("Choose two distinct, valid mock callsigns (up to 10 characters)")
    if not 0 <= args.loss <= 100:
        raise ValueError("--loss must be from 0 to 100 percent")
    if not 0 <= args.port_offset <= 57000:
        raise ValueError("--port-offset must be between 0 and 57000")
    selected_ports = ports(args.port_offset)

    with locked(directory):
        existing = read_state(directory)
        if existing and any(alive(x) for x in existing.get("processes", [])):
            raise RuntimeError("Mock bench is already running; use 'status' or 'stop'")
        if existing:
            stop_state(directory, existing, verbose=False)
        occupied = [p for p in selected_ports if port_is_open(p)]
        if occupied:
            raise RuntimeError("Refusing to use occupied localhost ports: " + ", ".join(map(str, occupied)) +
                               ". Another Data2G/fake-air service may own them.")
        a_conf, b_conf = directory / "a.conf", directory / "b.conf"
        write_config(a_conf, calls[0], selected_ports[0], selected_ports[1])
        write_config(b_conf, calls[1], selected_ports[2], selected_ports[3])
        # Do not silently reuse a modified config that could point to real hardware.
        for p, call, kiss, command in ((a_conf, calls[0], selected_ports[0], selected_ports[1]),
                                       (b_conf, calls[1], selected_ports[2], selected_ports[3])):
            text = p.read_text(encoding="utf-8")
            for required in (f"Callsign={call}", "Host=127.0.0.1",
                             f"KissPort={kiss}", f"CommandPort={command}",
                             "Source=none", "KeyRig=0"):
                if required not in text:
                    raise RuntimeError(f"Unsafe or stale mock configuration {p}: missing {required}")
            ensure_mock_fast_mode(p)
        plugin = install_plugin(directory, ragtime)
        env = os.environ.copy()
        env["RAGTIME_ARCADE_AUTO_SHOW"] = "0" if args.no_auto_show or args.native_tabs else "1"
        if args.native_tabs:
            env["RAGTIME_ARCADE_NATIVE_FOCUS"] = "1"
        if args.debug:
            env["RAGTIME_ARCADE_DEBUG"] = "1"
        env["RAGTIME_ARCADE_MOCK_LAYOUT"] = "1"
        env["PYTHONUNBUFFERED"] = "1"
        data = {"version": 1, "ragtime": str(ragtime), "plugin": str(plugin),
                "calls": list(calls), "processes": [], "started": time.time(),
                "headless": args.headless, "port_offset": args.port_offset,
                "native_tabs": args.native_tabs, "build_dir": str(build_dir)}
        save_state(directory, data)
        try:
            configure_graphics(env, args.headless, directory, data)
            spawn("fake-air", [str(fake_binary), "--bots", str(args.bots),
                               "--loss", str(args.loss),
                               "--port-offset", str(args.port_offset)], directory, env, data)
            wait_fake_air(data, selected_ports)
            for name, config in (("ragtime-a", a_conf), ("ragtime-b", b_conf)):
                spawn(name, [str(app_binary), "--config", str(config),
                             "--plugin", str(plugin)], directory, env, data)
            time.sleep(3.0)
            data["tiled_windows"] = tile_windows(env, data)
            failed = [x["name"] for x in data["processes"] if not alive(x)]
            if failed:
                raise RuntimeError("A mock process quit prematurely: " + ", ".join(failed))
            data["display"] = env.get("WAYLAND_DISPLAY") or env.get("DISPLAY")
            save_state(directory, data)
        except BaseException:
            stop_state(directory, data)
            raise
        print("Two-station fake-air bench started; NO RF, rig, or modem.")
        print("Station A:", calls[0], f"Ragtime KISS {selected_ports[0]} / commands {selected_ports[1]}")
        print("Station B:", calls[1], f"Ragtime KISS {selected_ports[2]} / commands {selected_ports[3]}")
        print("App 1 plugin:", plugin)
        print("Display:", data["display"], "(virtual)" if args.headless else "(desktop)")
        print("Window layout:", data.get("tiled_windows", 0), "of",
              2 if args.native_tabs or args.no_auto_show else 4,
              "windows tiled (X11 only)")
        print("Logs:", directory / "logs")
        print("Stop with: python3", Path(__file__), "stop --state-dir", directory)

    if args.smoke_seconds is not None:
        try:
            time.sleep(max(0.0, args.smoke_seconds))
            with locked(directory):
                now = read_state(directory)
                if not now:
                    raise RuntimeError("Mock bench state disappeared")
                failed = [x["name"] for x in now["processes"] if not alive(x)]
                if failed:
                    raise RuntimeError("Mock process died during smoke test: " + ", ".join(failed))
                # Each station's plugin data dir appears after Ragtime starts it.
                for config in (a_conf, b_conf):
                    folder = Path(str(config) + ".plugin-data") / "radio-arcade"
                    if not folder.is_dir():
                        raise RuntimeError("Radio Arcade plugin did not initialize: " + str(folder))
                print("SMOKE PASS: both Ragtime instances and both plugin data directories ready")
        finally:
            with locked(directory):
                now = read_state(directory)
                if now:
                    stop_state(directory, now)


def status(directory: Path):
    with locked(directory):
        data = read_state(directory)
        if not data:
            print("Mock bench is not running.")
            return
        print("State:", directory)
        print("Stations:", ", ".join(data.get("calls", [])))
        for item in data.get("processes", []):
            print("%-12s PID %-8d %s" % (item["name"], item["pid"],
                                          "running" if alive(item) else "exited"))
        print("Mock air:", "ready" if all(port_is_open(p) for p in ports(data.get("port_offset", DEFAULT_OFFSET))) else "not ready")
        print("Logs:", directory / "logs")


def stop(directory: Path):
    with locked(directory):
        data = read_state(directory)
        if not data:
            print("Mock bench is not running.")
            return
        stop_state(directory, data)
        print("Mock bench stopped. Logs and settings retained in", directory)


def main(argv=None):
    p = argparse.ArgumentParser(description="Launch two fully isolated Ragtime + Radio Arcade mock stations")
    p.add_argument("action", nargs="?", choices=("start", "stop", "status"), default="start")
    p.add_argument("--ragtime", type=Path, default=DEFAULT_RAGTIME)
    p.add_argument("--build-dir", type=Path, help="Ragtime build directory (default RAGTIME/build)")
    p.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    p.add_argument("--call-a", default="AG7SU")
    p.add_argument("--call-b", default="K7ABC")
    p.add_argument("--bots", type=int, default=0, help="extra simulated Ragtime stations (default 0)")
    p.add_argument("--loss", type=int, default=0, help="fake-air packet loss, 0-100 percent")
    p.add_argument("--port-offset", type=int, default=DEFAULT_OFFSET,
                   help="shift all fake-air ports (default: 400, keeps PixelQSO mock separate)")
    p.add_argument("--headless", action="store_true", help="use private Xvfb virtual display")
    p.add_argument("--no-auto-show", action="store_true", help="leave Radio Arcade windows closed initially")
    p.add_argument("--native-tabs", action="store_true", help="show Arcade in Ragtime native tabs, not extra Qt windows")
    p.add_argument("--debug", action="store_true", help="write plugin transport debug trace to each station's data directory")
    p.add_argument("--smoke-seconds", type=float, help="check health then stop after N seconds")
    args = p.parse_args(argv)
    try:
        if args.action == "start":
            start(args)
        elif args.action == "stop":
            stop(args.state_dir.expanduser().resolve())
        else:
            status(args.state_dir.expanduser().resolve())
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        print("Mock bench error:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
