# Card games beta — options and compatibility

Dots and Boxes, UNO, Poker, World Conquest and Wayfarer (IDs 14–18) display
a (Beta) label in the game catalog. Game IDs and CQ interest bits are stable.

At table creation Poker offers Five-card Draw, Texas Hold'em and Omaha.
For two players choose 5 hands, 10 hands, or unlimited (until a player is out
of virtual chips). Draw also has a legacy quick hand for 2–4 players.
Hold'em and Omaha are heads-up only in this release.

Both players start with 100 virtual chips and ante five (or the smaller
remaining stack) per hand. Check, call, fold, bet/raise 5/10/20 and effective
all-in are available. Draw has betting before and after exchanging up to
three cards. Hold'em has two hole cards, a flop, turn and river, with four
betting streets; the best five-card combination wins. Omaha has four hole
cards and requires exactly two of those plus three community cards.
Folds and ties settle pots deterministically. There is no cash, prize,
redeemable chip or wagering service.

The host's table options persist locally across restarts and are encoded in
the opening RF snapshot so all stations use the same rules. A legacy Poker
lobby without options still starts the original single quick Draw hand.

All card state remains fully public. Card backs in the UI do not conceal
anything on radio, in a database, or from a debugging client. The existing
55-byte Draw snapshot remains supported, as does the 77-byte Draw tournament
format (marker A2). Hold'em and Omaha use 77-byte snapshots with distinct
markers A3 and A4, including all 52 cards explicitly. Betting uses compact
one-byte actions. Existing peers must upgrade to decode the two new variants.
No Ragtime or Data2G source changes are required.

This is a beta ruleset, not cryptographically private poker: the deal is
reproducible from the public state. Play with trusted operators and virtual
chips only.
