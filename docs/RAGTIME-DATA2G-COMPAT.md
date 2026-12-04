# Standalone Ragtime/Data2G compatibility

The standalone Data2G transport supports **opt-in** `broadcast_framing=ragtime`
alongside `native` (the default pending real RF interoperability tests).
Settings are available in the desktop, TUI, web and CLI frontends.

Both `RAGAMES` (or the configured legacy group) and `D2G` are opened where
supported. Native TX remains on the legacy group. Ragtime TX goes only to
`D2G`, using App 1 (`0x50`) records, registered App ID 1, the compact
game representation and checked multipart reassembly. RX accepts both
group/format combinations and restores canonical v6 game packets. Incoming
Ragtime compact and full-v6 App CQ messages are restored before the game
engine. Every outgoing frame is bounded to 255 bytes.

Data2G Hands in Ragtime mode use the App 1 CRC tag/channel formula and
Ragtime v2 63-bit payload, not the native Radio Arcade formula. Outbound CQ
arms `HAND LISTEN` before the ACKMODE send, with Ragtime App Hands metadata.
Receive-side Hands replies use the heard reference, round, station and
channel count. Existing native Hands are retained on the legacy group.
The host handles PTT, channel access and local ACKMODE confirmation.

This code changes neither Ragtime nor Data2G. A failure to open `D2G`
disables compatible TX (the legacy mode may continue). No duplicate
over-the-air sends to both groups are performed. Legacy application station
identification/CWID controls are preserved. Metadata attribution in a
Ragtime record is not cryptographic proof of station identity.

Automated codec, round-trip, mock-port and Hands tests pass. **Still to
verify on a real modem:** standalone <-> plugin CQ/Hands, sessionless
gameplay/retries, source attribution, host REF timing, codeword airtime.
Do not change the default or release as full interoperable until validated.
The Ragtime frame codec is duplicated with PixelQSO; keep golden vectors
and code synchronized.
