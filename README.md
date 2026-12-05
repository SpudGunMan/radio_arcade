# Radio Arcade

## Start playing

**Already using Ragtime?** Get the plugin ZIP for your operating system from
[Releases](https://github.com/tcarwash/radio_arcade/releases), when available.
In Ragtime, open Settings → Plugins → Install plugin, select the ZIP and
enable Radio Arcade. Set your callsign and station locator in Ragtime.

**Using Data2G without Ragtime?** Open the standalone client. In Settings,
choose Broadcast · KISS, set your callsign, optional Maidenhead locator and
Data2G host (127.0.0.1 for a local modem). Use the recommended
Ragtime-compatible framing. The usual KISS/command ports are 8100/8300.
See the installation details below for supported packages and source installs.

**Play on a livestream:** Tune to the announced frequency and mode. Open
Arcade Live, select your show's source and join, or enter its game code and
click Load game. Select an answer or check your locator for DX Challenge,
then click Transmit. Joining and selecting are local; look for your callsign
on the show to see whether your radio submission was received.

[Step-by-step live show guide](docs/PLAY-LIVE.md) ·
[Technical and host guide](docs/ARCADE-LIVE.md)

## Choose your download

Use the [Releases page](https://github.com/tcarwash/radio_arcade/releases).
The following package naming applies to version 0.4.0 and later; earlier
releases may have only source-plugin downloads.

| Your computer | Ragtime plugin | Standalone |
|---|---|---|
| Windows x64 | unified-windows-x64.zip | standalone-windows-x64-setup.exe or ZIP |
| Linux x64 | unified-linux-x64.zip | standalone-linux-x64.zip |
| Mac with Intel processor | unified-macos-x64.zip | standalone-macos-x64.zip |
| Mac with Apple Silicon | unified-macos-arm64.zip | standalone-macos-arm64.zip |

For Ragtime, install the complete ZIP via Settings → Plugins → Install plugin.
Do not run the plugin binary directly. The plugin includes a native game
viewer and needs no separate Python environment. The full-game viewer uses
Ragtime's existing local controller, never a second radio connection.

For standalone Windows, run Setup and launch Radio Arcade from the Start
menu. The installer is per-user and leaves saved games and settings outside
the installation directory. For the portable ZIP, extract the entire folder
and run Radio Arcade.exe. On Linux, extract the ZIP, keep its directory
together, and launch Radio Arcade. On macOS, extract the app bundle and move
it to Applications. Current preview builds are not signed/notarized;
review the source and published checksums before running unfamiliar software.
Native platform validation is tracked in [release preparation](docs/RELEASE.md).

The standalone welcome screen offers local practice, radio play, and
receive-only observation. Local practice needs neither a callsign nor a modem.
The [source-only plugin](integrations/ragtime/README.md) remains available
for developers and compatible Python installations.

## Ragtime plugin integration (App 1)

Radio Arcade runs as a **Ragtime plugin** on Ragtime's current `main` branch,
with a native dashboard, game library, filterable table list, individual game
tabs, move history, guides, table chat with unread counts, and Ragtime turn
notifications. Tic-tac-toe, Connect Four, Nim, Hexxagon, Signal Siege, UNO, Poker,
Dots and Boxes, World Conquest and Wayfarer have playable native Ragtime boards and controls;
games with more specialized interfaces retain the optional Qt/browser UI.
Ragtime manages the Data2G radio, session lifecycle, airtime and safety;
Arcade supplies games, turn/commit logic, chat and synchronization. The
callsign menu can invite a station directly. The native game canvases retain
Radio Arcade's midnight-blue arena, mint/violet accents, game glyphs and
turn-status banners; surrounding controls remain Ragtime-native.

**Install from source, using Ragtime's native Plugins UI:** Clone this
repository, then in Ragtime select **Settings > Plugins > Install plugin...**
and choose **`integrations/ragtime/plugin.json`** from the checkout. Enable
**Radio Arcade**. That source folder is self-contained: it includes the game
engine, assets, and Ragtime Python SDK. No separate Ragtime source checkout,
pip installation, or preparation command is required.

**Install without cloning:** Choose the OS-specific unified plugin ZIP
from [Releases](https://github.com/tcarwash/radio_arcade/releases) and select
it in the same Ragtime installation dialog. The native-runtime ZIPs include
Python; the source-only plugin instead uses an installed Python interpreter.
In Ragtime builds with PR #229,
**click the Radio Arcade name on a game-invitation notice** in Broadcast
or Session to open that game tab, or the lobby if the game isn't stored
locally. This works for sent and received invitations without transmitting.

For maintainers: after editing `radio_arcade/`, run
`python3 scripts/sync_ragtime_plugin.py` before committing. Packaging and
tests reject an out-of-sync source plugin. An optional terminal installer is
also available at `integrations/ragtime/install.py`.
For a no-RF two-station test with native tabs, run
`python3 scripts/ragtime_two_station.py start --native-tabs` (two Ragtime
windows). Omit `--native-tabs` for the original four-window layout. The
Ragtime chat-card integration uses local invitation and game-state cards;
**Open game** is navigation only, while **Accept** sends the expected game
invitation-acceptance App packet after an explicit click. Older Ragtime builds
fall back to text notes. Use `stop` when done. See
[`integrations/ragtime/README.md`](integrations/ragtime/README.md) for
limitations, deployment, and no-RF testing.

## License

Radio Arcade's original source code, documentation, and assets are available
under the permissive [MIT License](LICENSE). You may use, copy, modify,
redistribute, sublicense, and sell copies, subject to the license notice.
Adding, removing, modifying, or reusing games and plugins is allowed; no
contribution agreement or permission request is required. Game ID and protocol
rules in the developer documentation are technical compatibility guidance for
stations that want to interoperate, not restrictions on private forks or code
reuse. Some bundled third-party materials have separate terms listed in
[Third-party notices](THIRD-PARTY-NOTICES.md).

Radio Arcade is a multiplayer game engine with desktop, terminal, and browser clients. Games use Data2G KISS broadcast or its connected endpoint; local practice against a simple computer opponent works without Data2G. Built-in games include tic-tac-toe, Nim, Connect Four, Hexxagon, Open Word Tiles, Scorched Earth, Signal Siege, Battleship Classic, and Battleship: Sea Warfare.

**New games (Beta):** Dots and Boxes, UNO, Poker, World Conquest and Wayfarer
are playable in desktop, web, terminal and native Ragtime tabs. UNO has a
bright color-matching table with hidden opponent hands; Poker offers Five-card
Draw, Texas Hold'em and Omaha, with virtual-chip tournaments configurable
when a new table is created. Poker tournament variants are currently
two-player. Card concealment is a UI convention only: underlying RF card
values remain explicit, readable bytes. See the [beta card-game release
notes](docs/CARD_GAMES_BETA.md), [UNO rules](docs/UNO.md), and
[Poker rules](docs/POKER.md).

**Battleship Classic** is available in the desktop and web clients; it keeps private fleets and reports the classic miss, hit,
and sunk results. **Battleship: Sea Warfare** adds a carrier fighter roll, a
one-use battleship double shot, submarine sonar, paid vessel moves, a destroyer
mine sweep, and optional hidden patrol-boat mine and inflatable decoy. Fleet
positions, mine placement, fighter rolls, and sinking ship IDs stay private.
Sea Warfare is also available in desktop and web, and uses one-byte calls and replies and an 80-byte public game snapshot.

**Signal Siege (prototype):** A 1–4-player cooperative deck-building game. In
solo practice, fight three interference waves; after waves one and two choose
one of three new cards to add to your rotating deck. Up to four radio stations
can join a hosted KISS broadcast table. Playing a card (including its support
target) and drafting a card each take **one game-action byte**. Other stations'
hands are rendered face-down even though they are part of the shared state:
this is a *UI convention, not cryptographic secrecy*. Your earned cards stay
with the saved game session, but there is no account-wide collection or custom
pre-match deck construction yet. See [Signal Siege rules](docs/SIGNAL-SIEGE.md).

**PICO-8 cartridges:** A reusable [`pico8/radio.lua`](pico8/radio.lua) SDK and
browser GPIO bridge now let cartridges own their game rules while Radio Arcade
handles multiplayer transport, sessions and committed events. Set
`RADIO_ARCADE_PICO8_CARTS` to a directory of trusted PICO-8 HTML exports, run
`radio-arcade-web`, and open `/pico8/` to launch or join a table. See the
[PICO-8 developer guide](pico8/README.md) for examples, checkpoint callbacks,
and restrictions. Native standalone PICO-8 isn't networked by this bridge.

**LÖVE2D and Godot 4:** First-pass adapters exchange compact, committed binary
actions over the same Radio Arcade transports. They share external-game ID 10,
while PICO-8 keeps ID 9. See the [engine adapter guide](adapters/README.md)
for setup, examples, debugging, and checkpoint limitations.

## Install and run

```sh
python -m pip install -e '.[all]'
radio-arcade
radio-arcade-tui
radio-arcade-web
```

### First five minutes — no radio needed

1. Run `radio-arcade` (desktop) or `radio-arcade-web` (browser), then choose
   **Play against the computer**. You don't need a callsign, modem, or antenna.
2. Choose a game card in the **Game library** and click **Play vs computer**.
   The turn banner tells you when to move; **How to play** explains each game.
3. Try Tic-tac-toe first, or Open Word Tiles to build words with rack tiles.
   In Word Tiles, **teal dashed tiles are an unsubmitted draft**, not a real
   move. The board accepts incomplete or invalid drafts while you're editing.
   Only **Submit word** commits a legal word; **solid tan tiles** are already
   on the board. The button remains disabled until the dictionary and score
   check passes.
4. After a turn, the opposing move is highlighted. Use **Replay last move**
   or **Table → Move history** for a second look. Completed matches appear
   under **Match history**; archiving hides a table without deleting results.

When you want real radio play, open **Settings**, choose broadcast or connected
mode, enter your amateur callsign, and configure Data2G. Invitations, moves,
acknowledgements, retries and side-chat messages may transmit publicly over RF.
Do not treat table chat as private.

The browser opens at `http://127.0.0.1:8765` by default. Its API does not
have built-in authentication; keep it on localhost or a trusted network.
Use `--callsign N0CALL --transport practice` to skip onboarding with a custom
practice name on desktop or TUI.

At narrow desktop window sizes, the Games, Table, and Chat tabs replace the
three-column layout; Station Settings scrolls inside its dialog. In broadcast
mode, open **Games → Find a game · CQ** to call for a specific game or any game.
Recent calls appear there for 15 minutes. Select a call and choose **Answer
selected CQ** to create a direct table invitation; for an Any game call, choose
the game first. The web client has the same controls under **Tables → Find a
game · CQ**, and the terminal client has them in its lobby.

### Finding other players with Show of Hands

In **broadcast mode**, open **Find a game · CQ**, select a game, then choose
**Call CQ · discover players**. On Data2G hosts that support Hands, decoded
stations appear in a list with their availability, game interests and
reception S/N. **Available stations bounce into the list** as their responses
arrive (the effect respects reduced-motion settings); select one to send the
normal game invitation. Busy or uninterested stations remain visible but
cannot be invited directly from that list.

**Availability & game interests** lets you choose Looking, Not looking, In
game or Busy, and which games you would enjoy playing. When Looking, being
in an active radio table automatically reports In game. **Automatic replies
are off by default** because they transmit. Observer mode and TX Disabled
never send automatic Hands. Check **Also send classic CQ** for mixed-version
stations. All discovery information is public and unencrypted.

The browser and desktop share the same response format and discovery policy.
Discovery currently covers game IDs 1–16; older Data2G hosts keep the
traditional CQ workflow. The hardware side of Hands still needs on-air
validation before relying on it for scheduled games; see
[protocol details](PROTOCOL.md#show-of-hands-player-discovery-experimental).

All three clients provide TX enable/disable, a transmission reason indicator, and local game deletion. For Broadcast · KISS, **Broadcast modem mode** applies a Data2G mode to this station's port; leave it blank for Data2G's default. Games may optionally declare `ui_clients = ("web",)` when their frontend is only available in the browser; by default, games appear in all three clients.

## Radio use

Disabled TX blocks radio sends from the client, including automatic acknowledgements and retries; it does not interrupt an in-flight transmission. Observer mode is receive-only except for an explicit snapshot request while TX is enabled. Game traffic is public radio traffic and is not encrypted.

All stations must use the same protocol version. See [PROTOCOL.md](PROTOCOL.md) for wire details.

**Protocol v6 minimizes on-air turns.** Once START establishes the roster,
a one-byte game move takes **9 application bytes** on the radio (8 bytes of
control/short-session reference + 1 action byte); a compact ACK takes **8**.
Four-player dealer tables share the same format, using a two-bit seat index.
The initial invitation/START, recovery, and other control traffic remain full
frames. For actual Data2G operation the station now defaults to **CWID ONLY**
(20 WPM, configurable): Data2G itself keys the callsign in Morse rather than
carrying extra station-ID packets inside Radio Arcade. If Data2G rejects that
command, Radio Arcade falls back to its original first/9-minute/final data-ID
policy and displays a warning. Configure this in desktop/web station settings
or using `--station-id-mode auto --cw-wpm 20` in the headless client.
All peers must run v6; operators must verify identification on their modem,
including at the end of KISS broadcast sessions. See the protocol ID section.

## Development

**Minimal turn payloads are a primary design goal for fluent radio gameplay.**
Send only the player's compact binary action and deterministically reconstruct
its effects on every station. Keep full state, scenery, and presentation data
out of normal turns; use compact snapshots for starting and recovering games.
Connect Four moves use **one byte** (column 0–6); its recovery board uses **7 bytes**
(previously 13). Scorched Earth moves use **two bytes**. These are game payload
sizes; the shared protocol envelope and radio framing add overhead. Word Tiles
placements use **3–6 bytes**, exchange/pass **1 byte**, and snapshots use sparse
positions or a bitmap according to which is smaller (20 bytes for an empty board).
Older saved moves and snapshots remain readable; upgrade both peers for new encodings.
Signal Siege uses one-byte card plays/drafts with a compact 19–49-byte initial
snapshot (depending on player count, growing to at most 57 bytes after drafts); packets still carry normal Radio Arcade
headers, callsigns, roster data, and hosted dealer commits.


The UI-independent engine API is documented in [ENGINE-API.md](ENGINE-API.md). Games register through the `radio_arcade.games` entry-point group; assigned IDs are in [GAME-CATALOG.md](GAME-CATALOG.md). Radio Civ is a separate desktop game: [apps/civ/README.md](apps/civ/README.md).

To open a two-window Scorched Earth match over a local simulated radio link, run `uv run python scripts/scorched_earth_two_window.py`. It uses no Data2G or RF hardware; press Ctrl+C to stop it.

Scorched Earth uses five distinct, deterministic **128-column panoramic maps**. The desktop battlefield pans horizontally; the web game adds a draggable minimap and zoom controls. Base terrain is regenerated from the shared map ID on both stations. Each two-byte weapon move deterministically traces its own shot and terrain deformation. Recovery snapshots replay compact **crater events** (column and weapon) for typical matches, without sending map geometry. Very long matches and migrated saves can fall back to sparse terrain differences when the event log grows too large. All stations in a match must upgrade to the same version before playing together.

Desktop, browser, and terminal clients share a match scoreboard with turn indicators, real points or HP, and final results. Completing a live match opens an animated result panel once; loading a finished save does not reopen it. Use **View match result** on desktop/web or **V** in the terminal to view the result again. Local practice names the winner; radio participants see Victory or Defeat.

Scorched Earth now has independent shot power (25–100%) and 0–90° aiming in desktop and web play. All stations must upgrade together. The DOS 1.5 comparison and next parity priorities are tracked in [SCORCHED-PARITY.md](SCORCHED-PARITY.md).

Scorched Earth camera controls (desktop/web): focus the map or minimap and use **WASD / arrow keys**, drag the main map, click to center, or click/drag the minimap. Camera panning does not consume a turn or fuel; **Drive** moves the tank.

Use **Forfeit game** in desktop/web/terminal, or `forfeit ID` in the CLI, to end the table and award the other player(s) the win. Chat and saved state remain available. All stations must use the current protocol **6**; upgrade every radio station together. High Scorched Earth shots now travel above the visible sky and fall back under gravity, with the camera following the full arc.

Hexxagon is available in desktop, terminal, and web clients, including local
practice and radio matches. Select a friendly stone, then a highlighted empty hex:
clone to an adjacent hex or jump two hexes, converting all adjacent enemy stones.
The 58-cell board starts with three stones per player and three central holes.
When the next player cannot move, remaining empty hexes go to the mover; the
larger army wins (equal counts draw). Rules follow [Yucata's Hexxagon rules](https://www.yucata.de/en/Rules/Hexxagon).
Clone actions are **one byte**, jumps **two bytes**, and snapshots **15 bytes**;
board geometry and captures are reconstructed locally. Game ID 8 is reserved.
All participating stations need an updated client to play this new game.
