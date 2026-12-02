# Globus interaction icon assets

The following **256 × 256 PNG** icons are bundled with the Radio Arcade web
assets and the Ragtime plugin package. They are optimized exports of the
generated app artwork. The full-resolution generated originals remain in the
ChatGPT conversation where the artwork was created.

| File | Purpose | Local web endpoint |
| --- | --- | --- |
| `radio_arcade/web_assets/globus-icon.png` | Generic Globus interaction indicator; transparent outside the rounded app tile | `/globus-icon.png` |
| `radio_arcade/web_assets/world-conquest-globus-icon.png` | World Conquest / Risk-on-Globus action | `/world-conquest-globus-icon.png` |

The World Conquest icon has **transparent corners outside the original blue rounded-square frame**, using the approved corrected artwork opacity. The frame, map, figures, arrows and dice remain fully visible. Do not flatten it against a black background.

Use these as icons for actions that actually interact with Ragtime Globus,
not for ordinary game moves. They are **graphic assets only**; they do not
enable the upstream Globus plugin API. For a small button, render at ~24–32 px
with `object-fit: contain`. Do not generate radio packets from the icon itself.

Example web markup:

```html
<img src="/globus-icon.png" width="24" height="24" alt="" aria-hidden="true">
<img src="/world-conquest-globus-icon.png" width="24" height="24" alt="" aria-hidden="true">
```

The PNGs are copied into `integrations/ragtime/radio_arcade/web_assets/` by
`scripts/sync_ragtime_plugin.py`; edit only the source under `radio_arcade/`.
