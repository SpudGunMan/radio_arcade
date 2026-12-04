import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "radio_arcade"))
from airtime_status import airtime_status

def test_budget_states():
    assert "offline" in airtime_status(SimpleNamespace(host_up=False))
    for left, expected in [(None,"unknown"),(0,"exhausted"),(8.4,"low"),(48.2,"48.2")]:
        assert expected in airtime_status(SimpleNamespace(host_up=True, seconds_left=left))
    assert "unrestricted" in airtime_status(SimpleNamespace(host_up=True, seconds_left=60, raw={"budget":{"unrestricted":True}}))

from airtime_status import AirtimeWait


class _Timer:
    def __init__(self, due, fn):
        self.due, self.fn, self.cancelled = due, fn, False

    def cancel(self):
        self.cancelled = True


class _Clock:
    def __init__(self):
        self.now = 0.0
        self.timers = []

    def _clock(self):
        return self.now

    def after(self, seconds, fn):
        timer = _Timer(self.now + seconds, fn)
        self.timers.append(timer)
        return timer

    def advance(self, seconds):
        self.now += seconds
        for timer in list(self.timers):
            if not timer.cancelled and timer.due <= self.now:
                timer.cancel()
                timer.fn()


def test_queue_countdown_does_not_emit_packets():
    plugin = _Clock()
    statuses = []
    wait = AirtimeWait(plugin, statuses.append)
    wait.queued(65)
    assert statuses[-1].endswith("01:05")
    plugin.advance(1)
    assert statuses[-1].endswith("01:04")
    wait.queued(10, prefix="Fragment 1/2: ")
    assert statuses[-1].startswith("Fragment 1/2:")
    plugin.advance(10)
    assert "estimate elapsed" in statuses[-1]
    before = len(statuses)
    plugin.advance(50)
    assert len(statuses) == before
    wait.queued(30)
    wait.clear()
    before = len(statuses)
    plugin.advance(30)
    assert len(statuses) == before
