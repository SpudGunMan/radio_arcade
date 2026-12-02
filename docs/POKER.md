# Poker — five-card draw

Poker is a friendly, no-stakes five-card draw game for 2–4 stations. Each player receives five cards, gets one opportunity to replace up to three, and the highest-ranked five-card hand wins. There is no betting or pot management; the table is about the draw and the bragging rights.

## Table presentation

- A station sees its own five card faces and can select up to three to discard.
- Other players are represented by five card backs and a turn/status label. Their faces stay hidden in the game UI, including at showdown.
- An observer sees card backs for every seat.
- The winner and the local player's hand remain visible at the end of the round.

This is presentation-only concealment. It is not a secrecy or anti-cheating boundary: a client that inspects its state can read the other hands.

## Radio protocol

The practice opponent uses a simple draw strategy: it keeps made hands, protects pairs and sets, and redraws weaker kickers/high-card hands. Practice games therefore complete the same draw/showdown flow without a radio link.

The existing game ID (16), 55-byte state encoding, and one-byte discard-mask action are unchanged. The snapshot continues to carry every player's five card IDs, the discard pile, and the remaining deck as ordinary readable bytes. No encryption, obfuscation, hidden-field encoding, or protocol compatibility change is introduced.

The discard action remains a five-bit mask in one byte: bit 0 selects card 1, bit 4 selects card 5, and at most three bits may be set. A zero mask means **stand pat**. The deck ordering remains the existing deterministic `poker-v1` ordering; this UI pass does not claim cryptographic privacy or alter dealing.
