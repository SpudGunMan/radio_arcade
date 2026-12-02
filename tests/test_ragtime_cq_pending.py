"""CQ pre-transmission status must reflect Ragtime's actual send state.

These are host-simulated tests. No radio or Data2G host is keyed.
"""
from __future__ import annotations

import tempfile
import time
import unittest

from radio_arcade.cq_status import cq_status
from radio_arcade.ragtime_integration import RagtimeArcade

try:
    from ragtime_plugin import FakeRagtime, Plugin, pump
except ImportError:
    FakeRagtime = None


@unittest.skipUnless(FakeRagtime is not None, "Ragtime Python SDK not installed")
class PendingCqTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.host = FakeRagtime(call="AG7SU", app=1, hands=True, hands_here=True)
        self.plugin = Plugin(app=1, name="Radio Arcade", version="0.3.0", max_data=240)
        self.bridge = RagtimeArcade(self.plugin, data_dir=self.tmp.name, enable_web=False)
        self.host.attach(self.plugin)
        pump(self.host)
        self.addCleanup(self.stop)

    def stop(self):
        self.plugin.stop()
        pump(self.host)

    def test_missing_host_hands_stops_without_repeated_cq_and_can_retry_explicitly(self):
        self.host.hands_here = False
        self.assertTrue(self.bridge.transport.supports_hands)  # manifest permission ≠ host availability
        self.bridge.engine.call_cq("tic-tac-toe")
        pump(self.host)
        self.assertFalse(self.bridge.transport._pending_cq)
        self.assertIsNone(self.bridge.transport._cq_retry_timer)
        self.assertEqual(self.host.sent, [])
        self.assertIn("NOT TRANSMITTED", self.bridge.tabs.cq_feedback)
        self.assertIn("Hands support", self.bridge.tabs.cq_feedback)
        self.host.advance(180)
        pump(self.host)
        self.assertEqual(self.host.sent, [])
        # Once the modem supports Hands, only a new operator request goes out.
        self.host.hands_here = True
        self.bridge.engine.call_cq("tic-tac-toe")
        pump(self.host)
        self.assertEqual(len(self.host.sent), 1)
        self.assertIn("transmitted", self.bridge.tabs.cq_feedback)

    def test_queue_hold_reports_actual_reason_and_does_not_claim_transmission(self):
        self.host.held["broadcast"] = "receive_only"
        self.bridge.engine.call_cq("tic-tac-toe")
        pump(self.host)
        self.assertEqual(len(self.host.sent), 1)
        self.assertEqual(self.host.sent[0].state, "queued")
        self.assertIn("not yet on air", self.bridge.tabs.cq_feedback)
        self.assertIn("receive only", self.bridge.tabs.cq_feedback)

    def test_pretransmission_retry_budget_expires_without_late_radiation(self):
        self.host.reject_next("queue_full", "after", 5.0)
        self.bridge.engine.call_cq("tic-tac-toe")
        pump(self.host)
        self.assertEqual(len(self.host.sent), 0)
        self.assertIn("queue full", self.bridge.tabs.cq_feedback)
        self.assertIsNotNone(self.bridge.transport._cq_retry_timer)
        # Force the original request to have expired; the timer must decline
        # to retransmit even if the host subsequently becomes available.
        self.bridge.transport._pending_cq_started = time.monotonic() - 121
        self.host.advance(5.0)
        pump(self.host)
        self.assertEqual(self.host.sent, [])
        self.assertIsNone(self.bridge.transport._pending_cq)
        self.assertIn("NOT TRANSMITTED", self.bridge.tabs.cq_feedback)
        self.assertIn("two minutes", self.bridge.tabs.cq_feedback)

    def test_queue_status_messages_distinguish_budget_channel_and_hold(self):
        self.assertIn("airtime budget", cq_status("rollcall_queued", {"why": "budget", "after_s": 42}))
        self.assertIn("42s", cq_status("rollcall_queued", {"why": "budget", "after_s": 42}))
        self.assertIn("free channel", cq_status("rollcall_queued", {"why": "channel"}))
        self.assertIn("paused", cq_status("rollcall_queued", {"why": "held", "held": "paused"}))
        self.assertIn("NOT TRANSMITTED", cq_status("rollcall_finished", {"outcome": "hands_unavailable"}))
        self.assertNotIn("pending", cq_status("rollcall_waiting", {"reason": "queue_full", "after_s": 8}))

    def test_normal_hands_cq_still_transmits_and_completes(self):
        self.bridge.engine.call_cq("tic-tac-toe")
        pump(self.host)
        self.assertEqual(len(self.host.sent), 1)
        self.assertIn("transmitted", self.bridge.tabs.cq_feedback)
        self.host.advance(25)
        pump(self.host)
        self.assertIsNone(self.bridge.transport._pending_cq)
        self.assertIsNone(self.bridge.transport._pending_cq_started)
        self.assertIn("complete", self.bridge.tabs.cq_feedback)


if __name__ == "__main__":
    unittest.main()
