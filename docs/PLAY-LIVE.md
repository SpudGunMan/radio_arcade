# Play along with Radio Arcade Live

You can watch any public show in a browser without a radio. To compete,
you need a configured amateur radio station, a Data2G modem, and either
Ragtime with the Radio Arcade plugin or the standalone Radio Arcade client.
Operate within your license privileges. Nothing on the spectator website
transmits radio signals.

## 1. Install and set up your station

- **Ragtime:** Download the matching plugin ZIP from the Radio Arcade
  [releases](https://github.com/tcarwash/radio_arcade/releases) page. Install
  it through Settings → Plugins, enable it, and configure your callsign and
  locator in Ragtime. Allow plugin transmissions when ready to operate.
- **Standalone:** Follow the [installation guide](../README.md). Open Settings,
  enter your callsign and optional locator, select Broadcast · KISS and
  Ragtime-compatible framing. Connect to your Data2G modem (normally
  localhost, command port 8300, KISS port 8100).

## 2. Join the show

Open Arcade Live. Choose Show source(s) and select the host, or add the
show's website address (and feed credentials only if the host supplies them).
Click Join current show / Join live show when available. The next round
loads automatically while following. Alternatively, enter the 4-character
game code or the longer code displayed on the broadcast, then click Load game.
Manual codes work without an internet feed; keep them current yourself.

## 3. Send your answer

Tune to the host's current announced frequency and mode. Select an answer
or map location, then click Transmit answer or Transmit vote. For DX
Challenge, check the four-character Maidenhead square, then click Transmit
check-in. Ragtime supplies its station locator; standalone uses the locator
in Settings. Only the four-character square goes on air, not your exact
location. A different square can be entered for a portable operation.
No additional confirmation or Enter key is required. Loading and choosing
never transmit. Transmit requests are subject to radio permissions and airtime
limits. A queued request does not mean the host has heard it.

## 4. Watch the result

Watch for your callsign and points on the livestream. Correct regular
answers earn 100 points; DX uses the best located receiver distance in the
round, from 25 to 200 points (100 at 2,000 km). Repeated receptions do not
stack points. Check-ins without a known receiver location are unscored.

## If something does not work

- No show feed: check the selected host/address, or use the current manual code.
- Transmit disabled: check your selection or grid, TX permission, connection
  and round timer. An expired or disconnected followed round cannot be sent.
- Not heard: verify radio frequency, modem/audio settings, and that the round
  is open. A submitted answer is not a delivery acknowledgment.
- No suitable radio setup yet? Practice offline in the game library, or
  spectate on the show's website.

### Station locator and reception records

Set your Maidenhead station locator in Settings (Ragtime station settings for the plugin). Arcade Live sends the first four characters automatically with explicit check-ins and answers when the host supports locator-bearing submissions. Manual game codes assume a current host; following an older feed without distance-scoring support keeps the legacy answer format. DX requires a configured locator; QRP and other games can still be played without one. No locator is inferred from the computer's location. SNR records use receiver-reported packet metadata, not additional RF payload.
