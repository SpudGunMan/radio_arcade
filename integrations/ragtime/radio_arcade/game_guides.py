"""Short, shared guides for the built-in games. No game logic lives here."""
GUIDES = {
    "wayfarer": ["A shared game ID grows the same mysterious 256-room world for every station.",
                  "Use the compass to travel without radio, or plan a route with several commands.",
                  "Discoveries collect quietly in your satchel. Only the third useful discovery, or Make camp, sends a batch, marked 📡.",
                  "Seek eight relics and an opened vault; the coordinator confirms unique claims."],
    "world-conquest": [
        "Choose Quick Conquest or Classic seeded rules when creating a table. Both use the same compact deterministic map and dice.",
        "Reinforce: commit a batch of armies or place them one region at a time, then attack adjacent opponents.",
        "In Classic, successful conquests earn one Risk card at the end of your turn. Trade matching sets for more armies; five cards require a trade before reinforcement.",
        "Classic captures must move at least the number of dice used in the final attack. Classic fortification is between adjacent friendly regions; Quick permits connected paths.",
        "Conquer the map to win. In two-player Classic, defeating the other human wins even if neutrals remain.",
    ],
    "dots-and-boxes": ["Select a dashed edge. Complete a box to score and take another turn.", "Claim the most boxes to win."],
    "uno": ["Your colored cards are face-up; opponents' cards are shown as backs. The on-wire game state is still public.", "Play a card that matches the active color or face on the discard pile. Skip, Reverse and +2 change the next turn; Wild lets you choose any color.", "You can draw and pass instead of playing. The first player to empty their hand wins. A single remaining card automatically displays UNO! on the table. No extra RF message is required."],
    "poker": ["Your cards are face-up; opponents are face-down. Radio state remains public.", "At a two-player table choose 5 hands, 10 hands, or Unlimited. Both players get 100 play chips; each hand antes 5. Check, bet, raise, call, or fold before and after the draw.", "Select up to three discards or stand pat. The match ends at the hand limit or when a player runs out of chips after a hand. Quick single-hand play remains available."],
    "tic-tac-toe": ["Choose an empty square to place your mark.", "Make three in a row horizontally, vertically or diagonally to win. A full board without a winner is a draw."],
    "nim": ["Choose one pile and remove one or more stones from it.", "Take the last remaining stone to win. Plan ahead so your opponent must leave you a winning move."],
    "connect-four": ["Choose a column to drop a disc into the lowest empty space.", "Connect four discs horizontally, vertically or diagonally. A full board without a winning line is a draw."],
    "open-word-tiles": ["Choose a starting square and Across or Down. Click or drag rack tiles, or type a word. The first word must cover H8.", "Connect later words to the existing board. All formed words must be in the game's dictionary. Assign a blank with {A}, for example.", "Teal dashed tiles are a local draft, not a completed move. Only Submit word commits a legal word; invalid drafts can be edited freely. Tan solid tiles are already on the board.", "Check the live score before submitting. Premium squares multiply the appropriate letter or word. Exchange tiles or pass instead of placing; racks are open information."],
    "battleship-classic": ["Arrange all five ships on your private board. Rotate with R, undo mistakes or randomize, then deploy.", "Choose an uncalled square in enemy waters. White circles are misses, red crosses hits and amber S markers sunk ships.", "When a vessel sinks, its owner reveals that wreck and the full ship sprite appears on your firing board. Remaining ships stay private. Sink every ship to win."],
    "sea-warfare": ["Deploy six ships, optionally a mine and a decoy. The fleet stays private.", "Fire at enemy waters or use the available tactical abilities. A salvo covers two adjacent squares, sonar scans a column, and movement uses limited supplies.", "Your fleet and enemy waters appear side by side on wide screens. Sunk ships reveal their hulls; afloat ships remain hidden. Destroy the enemy fleet to win."],
    "scorched-earth": ["Center on either tank, zoom or pan the battlefield; toggle projectile following as desired.", "Choose ammunition, aim angle and power. The dotted path predicts the shot. Shift + arrows adjust aim precisely.", "Fire to attack. Buying a round in the armory uses your turn; check cost and remaining ammunition. Destroy the opposing tank to win."],
    "hexxagon": ["Select a friendly piece, then an empty neighboring hex to clone it or a hex two steps away to jump.", "A move converts adjacent opposing pieces. Grow your territory and finish with more pieces than your opponent."],
    "signal-siege": ["Work together to survive interference and defeat the boss.", "Read card effects and choose actions during battle, then draft cards when prompted. Watch station health and team progress."],
}


def guide_for(key):
    return GUIDES.get(key, ["Use the game's available controls and follow its turn indicator. This game has no built-in guide yet."])
