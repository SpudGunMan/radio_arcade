# Release 0.4.0 preparation

This release aligns the plugin and standalone application versions. Player
setup, Live round entry, station locators, chat layout, read-only show feed,
DX scoring, and broadcast effects are included. DX scores are recalculated
from stored reception distances with the new scoring curve.

## Distribution

The native CI matrix builds four OS-specific Ragtime plugin ZIPs and four
standalone ZIPs, plus a Windows per-user installer. The standalone build
runs a packaged, offscreen smoke test (welcome/settings, local practice
engine, Live view, bundled question/map/word data). No RF is used. The
Ragtime source packaging test exercises a simulated station handshake.

## Multiplayer recovery

Directed games now acknowledge only successfully applied or valid duplicate
commits. A missing revision triggers a rate-limited sync request; an
exhausted directed COMMIT escalates to the existing reliable snapshot
protocol after its last response window. A received snapshot ACK retires
older covered commit retries. Players can explicitly resync or resend a
pending move without restarting a game. Hosted broadcast games retain their
existing manual recovery model to avoid per-player automatic ACK bursts.
Same-revision conflicting snapshots remain rejected; investigate actual
deterministic divergence separately. No packet format or game code changes.

## Before publishing

- [ ] Investigate and resolve remaining broad-suite failures; do not hide
  failures by excluding tests. Baseline comparison at 9eda6da reproduced
  the known modem discovery, practice UI/web, external engine and separate
  civilization-app failures.
- [ ] Confirm four target-native package builds, install/upgrade paths and
  launch tests; verify Windows Setup, both macOS architectures and Linux
  from clean extracted packages.
- [ ] Ensure public read-only default live feed works without a custom
  credential (currently external HTTP 401); manual codes remain usable.
  Do not distribute private gateway credentials.
- [ ] Verify macOS signing/notarization and Windows publisher signing status;
  document unsigned builds accurately.
- [ ] Publish checksums alongside exactly the artifacts from the tested
  release commit; verify installation links.
- [ ] Deploy matching host/site renderer and scoring version together at an
  operator-chosen time; no interruption of the ongoing broadcast.
