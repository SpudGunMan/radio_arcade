# UNO (Beta) — colorful, public-state card table

Radio Arcade's UNO is a simplified, radio-friendly 56-card variant for
2–4 players: one each of 0–9, Skip, Reverse and Draw Two in red, yellow,
green and blue, plus four Wild cards.

Your cards appear face-up; opponents have decorative backs and card counts.
The active color and top discard are visible to all. Match color or face, or
play a Wild and choose the next color. Drawing one card ends your turn (it
does not give you a second play). Skip, Reverse and Draw Two advance the turn
automatically; in two-player games Reverse also skips the opponent.
No Draw Two stacking is supported.

An UNO! badge appears automatically when someone has one card, without an
extra radio message. The first to empty their hand wins. Practice mode has
a computer opponent.

Card concealment is purely on-screen. RF state still contains every ID in
ordinary bytes. UNO retains game ID 15 and its original state and action
formats: two-player snapshots are 64 bytes, four-player snapshots 66 bytes,
normal moves/draws are one byte, Wild/color moves are two bytes.
