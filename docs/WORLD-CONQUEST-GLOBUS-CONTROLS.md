# World Conquest on Ragtime Globus

The game uses **one map** at a time. In a World Conquest native Ragtime tab,
choose **Play on Globus** to display the territories and army counts on the
Globus map. The duplicate native map is replaced by a compact command desk:
current phase, planned placements, source/target and the usual transmit-marked
action buttons. **Back to map** restores the original in-plugin territory
map, and removes Globus overlays and its context menu. Existing game state,
scores, replay, wire protocol and RF packets are unchanged.

## Globus right-click menu

Ragtime SDK 1.8.0 supports `set_globus_menu(items)` and
`on_globus_menu(item, click)`; the host displays this plugin's submenu on the
Globus context menu and reports the clicked mark/coordinates. Radio Arcade
installs a phase-aware menu while World Conquest uses Globus:

| Phase | Native Globus menu actions |
| --- | --- |
| Reinforce | Select territory; stage +1 army; stage remaining armies; commit placements 📡; clear; trade Risk cards 📡 when available |
| Attack | Select territory; choose attack source; choose target; roll once 📡; fight all 📡; finish attacks 📡 |
| Fortify | Select territory; choose source; choose target; move 1 army 📡; move max 📡; end turn 📡 |

Click actions (`select`, stage, choose source/target) only update the local
plan; they **do not transmit**. Right-click is precise: staging a
territory requires one of this plugin's own region or army marks. Context
menus on empty globe/station marks cannot accidentally select a territory.
The 📡-marked actions are explicit user commands; they follow the *existing*
ArcadeService validation and RF action path, exactly like native buttons.
The host's menu applies to any point on Globus (not just mark positions), so
an action requiring a territory does nothing when no corresponding Arcade
territory mark was clicked.

The menu is reconfigured when the game phase changes, disabled while a
transmission is pending or it is not the operator's turn, and removed when
Globus mode ends. Starting Globus Geography disables World Conquest layers
and menu first, so a Geography answer cannot be treated as a Conquest move.
The native tab still permits mouse or keyboard action without a context menu.

## Compatibility

The map/listener capability remains optional for older Ragtime builds. The
right-click submenu is only installed if the SDK exposes `on_globus_menu`
and `set_globus_menu`. No new RF messages, new hardware or game-state version
are required. To exercise the interactions in two stations, run
`tests/test_globus_final_api.py` under Ragtime SDK 1.8.0+.
