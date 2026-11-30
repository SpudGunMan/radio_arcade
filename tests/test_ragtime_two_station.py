"""Fast offline checks for the two-Ragtime/two-Arcade launcher."""
from pathlib import Path
import json
import os
import socket
import subprocess
import tempfile
import unittest

from scripts.ragtime_two_station import (
    DEFAULT_OFFSET, alive, ensure_mock_fast_mode, pid_birth, ports, read_state,
    save_state, write_config, port_is_open,
)


class RagtimeTwoStationLauncherTests(unittest.TestCase):
    def test_offset_leaves_default_fake_air_untouched(self):
        self.assertEqual(ports(0), (8100, 8300, 8110, 8310))
        self.assertEqual(ports(DEFAULT_OFFSET), (8500, 8700, 8510, 8710))
        self.assertTrue(set(ports(0)).isdisjoint(ports(DEFAULT_OFFSET)))

    def test_config_is_localhost_no_radio_and_two_distinct_stations(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.conf", Path(tmp) / "b.conf"
            write_config(a, "AG7SU", *ports(DEFAULT_OFFSET)[:2])
            write_config(b, "K7ABC", *ports(DEFAULT_OFFSET)[2:])
            for conf in (a, b):
                text = conf.read_text()
                self.assertIn("Host=127.0.0.1", text)
                self.assertIn("Source=none", text)
                self.assertIn("KeyRig=0", text)
            self.assertIn("Callsign=AG7SU", a.read_text())
            self.assertIn("KissPort=8510", b.read_text())
            self.assertFalse(a.stat().st_mode & 0o077)

    def test_upgrade_blank_mock_gear_preserves_explicit_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "a.conf"
            write_config(cfg, "AG7SU", 8500, 8700)
            initial = cfg.read_text()
            self.assertIn("Mode=w48-qpsk-r1/2", initial)
            cfg.write_text(initial.replace("Mode=w48-qpsk-r1/2", "Mode="))
            ensure_mock_fast_mode(cfg)
            self.assertIn("Mode=w48-qpsk-r1/2", cfg.read_text())
            cfg.write_text(cfg.read_text().replace("Mode=w48-qpsk-r1/2", "Mode=qpsk-r1/3"))
            ensure_mock_fast_mode(cfg)
            self.assertIn("Mode=qpsk-r1/3", cfg.read_text())

    def test_existing_config_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "a.conf"
            cfg.write_text("custom config")
            write_config(cfg, "AG7SU", 8500, 8700)
            self.assertEqual(cfg.read_text(), "custom config")

    def test_state_roundtrip_and_pid_birth(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            state = {"processes": [{"name": "this-test", "pid": os.getpid(),
                                    "birth": pid_birth(os.getpid())}]}
            self.assertIsInstance(state["processes"][0]["birth"], int)
            save_state(path, state)
            self.assertEqual(read_state(path), state)
            self.assertTrue(alive(state["processes"][0]))
            self.assertFalse(alive({**state["processes"][0],
                                   "birth": state["processes"][0]["birth"] + 1}))

    def test_port_probe_local_socket_only(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen(1)
            self.assertTrue(port_is_open(s.getsockname()[1]))


if __name__ == "__main__":
    unittest.main()
