# Poker — five-card draw

Poker is a friendly five-card draw game for 2–4 stations, with no real money or prizes. Each player receives five cards and can replace up to three. Play one quick hand without betting, or choose a heads-up play-chip tournament.

## Table presentation

- A station sees its own five card faces and can select up to three to discard.
- Other players are represented by five card backs and a turn/status label. Their faces stay hidden in the game UI, including at showdown.
- An observer sees card backs for every seat.
- The winner and the local player's hand remain visible at the end of the round.

This is presentation-only concealment. It is not a secrecy or anti-cheating boundary: a client that inspects its state can read the other hands.

## Radio protocol

The practice opponent uses a simple draw strategy: it keeps made hands, protects pairs and sets, and redraws weaker kickers/high-card hands. Practice games therefore complete the same draw/showdown flow without a radio link.

The existing game ID (16), legacy 55-byte single-hand state encoding, and one-byte discard-mask action are unchanged. The snapshot continues to carry every player's five card IDs, the discard pile, and the remaining deck as ordinary readable bytes. No encryption, obfuscation, hidden-field encoding, or protocol compatibility change is introduced.

The discard action remains a five-bit mask in one byte: bit 0 selects card 1, bit 4 selects card 5, and at most three bits may be set. A zero mask means **stand pat**. The deck ordering remains the existing deterministic `poker-v1` ordering; this UI pass does not claim cryptographic privacy or alter dealing.

## Heads-up play-chip tournaments

At table creation, a two-player game can select **5 hands**, **10 hands**, or
**Unlimited**, and the poker variant. Older quick-hand tables retain the
first-draw duration selector for compatibility. Three- and four-player tables
remain quick Five-card Draw only.

Each tournament starts with 100 virtual chips per station. Both ante five
chips (or the smaller remaining stack). Betting takes place before and
after the draw: check, call, fold, bet/raise 5, 10 or 20, or commit the
effective remaining stack. Wagers are capped at the smaller available
effective stack, so no side pots are needed. A called all-in before the
draw still lets both players draw; no further betting is possible.
Folds immediately settle the hand **without revealing undealt community
cards**. Folding pre-flop leaves all five board cards face-down; folding on
the flop keeps only three face-up; later folds preserve the cards already
revealed. A called all-in reveals all five community cards for the runout.
The display labels these outcomes as a fold or showdown rather than leaving
the last betting street as the apparent active phase. Existing saved hands
from older builds are still readable, but their views mask unreached streets.
Ties split the pot. Next hand deals
a new public deterministic deck, alternating opening seat. The match
ends at the selected hand limit or when a player has zero chips after
settlement. The larger remaining stack wins; equal stacks tie. Unlimited
has no configured hand limit, subject to the engine's finite revision
counter. All chips are virtual, with no cash or redeemable prizes.

The legacy 55-byte snapshot and discard mask remain supported. New
tournament state uses marker 0xA2 and a 77-byte public snapshot: match
limit, phase, seat, hand counter, public deal seed, stacks, pot, street
commitments, check/draw counts, last result, and all 52 explicit card
IDs. The first deal varies by game session. New one-byte actions
32–34 select the match length; 48–54 are check/call, fold, bet/raise 5,
10, 20, effective all-in, and next hand. Tournament play requires both
stations to run the updated version. No Ragtime or Data2G changes.
