# Standalone Ragtime/Data2G compatibility

Stage 1: protocol codec and App 1 adapter. No dependency on Ragtime at runtime.
`ArcadeFraming.tx` emits one or more 255-byte-bounded broadcast frames;
`rx` validates and reconstructs legacy, compact and fragmented packets. The
inner application protocol and existing plugin remain unchanged.

The adapter is not yet connected to the live transport. Next steps:
- Open D2G and the configured legacy broadcast group; preserve port identity.
- Select Ragtime-compatible TX or native TX, and accept both on RX.
- Disable native roster-only compact TX in framed mode, using App 1 compact
  packets instead. Preserve application station ID and TX-disable semantics.
- Coordinate HAND LISTEN/SEND with Ragtime's app-specific tag and 63-bit
  format; do not advertise compatible Hands until tested.
- Test live ACKMODE/ref handling and old/new app interop before default switch.
- Verify real airtime at codeword boundaries. Do not transmit duplicate copies
  to both groups by default.

The codec is mirrored in PixelQSO; keep the two source files and golden
vectors synchronized. Outer attribution is not cryptographic authentication.
