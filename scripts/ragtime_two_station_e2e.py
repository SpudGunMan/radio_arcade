#!/usr/bin/env python3
"""No-RF real-stack check: two running Ragtime App 1 plugin stations play a turn.

Requires the separate two-station launcher to be running. This does NOT use the
FakeRagtime Python double: it sends actual Ragtime App records through the
C++ Ragtime and fake-air host. It creates a new tic-tac-toe game.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib import request
from urllib.error import URLError

from ragtime_two_station import DEFAULT_STATE, alive, port_is_open, ports, read_state


def endpoints(run: dict) -> dict[str, str]:
    parents = {item["name"]: item["pid"] for item in run["processes"]}
    listing = subprocess.check_output(["ps", "-e", "-o", "pid=,ppid=,args="], text=True)
    children = {}
    for line in listing.splitlines():
        fields = line.strip().split(None, 2)
        if len(fields) == 3 and fields[2].endswith("main.py"):
            children[int(fields[1])] = int(fields[0])
    ss = subprocess.check_output(["ss", "-ltnp"], text=True)
    result = {}
    for name in ("ragtime-a", "ragtime-b"):
        pid = children.get(parents[name])
        if pid is None:
            raise RuntimeError(name + " has no live Radio Arcade plugin child")
        for line in ss.splitlines():
            if f"pid={pid}," not in line:
                continue
            addr = line.split()[3]
            if addr.startswith("127.0.0.1:"):
                result[name] = "http://" + addr
                break
        if name not in result:
            raise RuntimeError("No localhost Radio Arcade API for " + name)
    return result


def http(base: str, path: str, obj=None):
    data = None if obj is None else json.dumps(obj).encode("utf-8")
    req = request.Request(base + "/api/" + path, data=data, headers={"Content-Type": "application/json"},
                          method="GET" if data is None else "POST")
    with request.urlopen(req, timeout=5) as resp:
        return json.load(resp)


def check(run: dict, timeout: float):
    for process in run["processes"]:
        if not alive(process):
            raise RuntimeError(process["name"] + " is not running")
    if not all(port_is_open(p) for p in ports(run["port_offset"])):
        raise RuntimeError("The mock fake-air ports are not ready")
    url = endpoints(run)
    print("Ragtime A:", url["ragtime-a"], "Ragtime B:", url["ragtime-b"], flush=True)
    def states():
        a = http(url["ragtime-a"], "state")
        b = http(url["ragtime-b"], "state")
        return a, b
    def await_state(label, predicate):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            a, b = states()
            if predicate(a, b):
                print("PASS", label, flush=True)
                return a, b
            time.sleep(0.25)
        raise AssertionError(label + ": " +
                             str([[(s["status"], s["revision"]) for s in side["sessions"]]
                                  for side in states()]))
    await_state("both plugin engines ready",
                lambda a, b: a["ready"] and b["ready"] and a["connected"] and b["connected"])
    result = http(url["ragtime-a"], "command", {"command": "create_game", "game": "tic-tac-toe",
                                                 "peer": run["calls"][1]})
    sid = result["session_id"]
    print("Created game:", sid, flush=True)
    await_state("invite arrives on B",
                lambda a, b: any(s["id"] == sid and s["status"] == "invited" for s in b["sessions"]))
    http(url["ragtime-b"], "command", {"command": "accept_invite", "session_id": sid})
    await_state("both sessions active",
                lambda a, b: all(any(s["id"] == sid and s["status"] == "active" for s in side["sessions"])
                                 for side in (a, b)))
    http(url["ragtime-a"], "command", {"command": "legal_action", "session_id": sid, "action": "00"})
    await_state("move commits on both ends",
                lambda a, b: all(any(s["id"] == sid and s["revision"] >= 1 for s in side["sessions"])
                                 for side in (a, b)))
    a, b = states()
    x, y = [next(s for s in side["sessions"] if s["id"] == sid) for side in (a, b)]
    if x["view"] != y["view"]:
        raise AssertionError("The two stations disagree about the board")
    print("PASS both stations share the same tic-tac-toe board after a real fake-air turn", flush=True)
    return True


def main():
    ap = argparse.ArgumentParser(description="End-to-end Radio Arcade/Ragtime fake-air test")
    ap.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--timeout", type=float, default=45)
    args = ap.parse_args()
    run = read_state(args.state_dir.expanduser().resolve())
    if not run:
        ap.error("Launch the mock bench first: python3 scripts/ragtime_two_station.py start")
    try:
        check(run, args.timeout)
    except (RuntimeError, AssertionError, ValueError, OSError, subprocess.SubprocessError, URLError) as exc:
        print("FAIL:", exc, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
