"""Local Ragtime budget presentation; never changes on-air data."""

def airtime_status(transport):
    if not getattr(transport, "host_up", False):
        return "Ragtime offline"
    budget = (getattr(transport, "raw", {}) or {}).get("budget", {})
    if getattr(transport, "unrestricted", budget.get("unrestricted", False)):
        return "Ragtime airtime unrestricted"
    left = getattr(transport, "seconds_left", None)
    if left is None:
        return "Ragtime airtime unknown"
    if left <= 0:
        return "Ragtime airtime exhausted"
    if left <= 10:
        return f"Ragtime airtime low: {left:.1f} s left"
    return f"Ragtime airtime: {left:.1f} s left"


class AirtimeWait:
    """Local display clock for Ragtime's per-message budget wait.

    The host's after_s is an estimate, not a promise of RF airtime.
    All ticks are UI-only and never submit or retry a packet.
    """
    def __init__(self, plugin, on_tick):
        self.plugin = plugin
        self.on_tick = on_tick
        self.due = None
        self.timer = None
        self.prefix = ""

    def clear(self):
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        self.due = None

    def queued(self, after_s, prefix=""):
        import math
        self.clear()
        self.prefix = prefix
        if isinstance(after_s, (int, float)) and math.isfinite(after_s) and after_s > 0:
            self.due = self.plugin._clock() + after_s
        self._tick()

    def _tick(self):
        import math
        self.timer = None
        if self.due is None:
            self.on_tick(self.prefix + "Waiting for Ragtime airtime budget")
            return
        remaining = max(0, math.ceil(self.due - self.plugin._clock()))
        if remaining == 0:
            # Ragtime can still be waiting for a channel or another burst.
            self.on_tick(self.prefix + "Ragtime budget estimate elapsed · still queued")
            self.due = None
            return
        self.on_tick(self.prefix + "Waiting for Ragtime airtime · %02d:%02d" %
                     (remaining // 60, remaining % 60))
        self.timer = self.plugin.after(min(1.0, remaining), self._tick)
