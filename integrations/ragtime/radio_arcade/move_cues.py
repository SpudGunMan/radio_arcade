"""Public, presentation-only location of the latest opposing move.

Never inspect or return a player's private deployment data. Read committed
actions and deterministic public snapshots. The cue is intentionally not a
reconstructed private-board result.
"""


def cue_for(game, row, moves, snapshots, viewer, *, include_own=False):
    if row["state"] is None:
        return None
    players=tuple(row["players"])
    latest=game.decode_state(row["state"])
    from .wire import FORFEIT_ACTION
    for move in reversed(moves[-20:]):
        actor=move["actor"]
        action=move["body"]
        if not action or (actor == viewer and not include_own):
            continue
        if action == FORFEIT_ACTION or (action == b"\x7f" and game.key in ("battleship-classic", "sea-warfare")):  # setup / forfeit are not board moves
            continue
        before_bytes=snapshots.get(move["revision"] - 1)
        after_bytes=snapshots.get(move["revision"])
        if not before_bytes or not after_bytes:
            continue
        try:
            before=game.decode_state(before_bytes)
            after=game.decode_state(after_bytes)
            kind=game.key
            indices=[]
            board="main"
            outcome="move"
            details=[]
            effect={}
            if kind in ("battleship-classic","sea-warfare"):
                if actor not in players or action[0]>=190:
                    continue
                # A CALL is the move we animate, not the subsequent report.
                # Some Sea Warfare abilities affect multiple squares.
                if action[0]<100:
                    indices=[action[0]]
                elif kind=="sea-warfare" and 100<=action[0]<=189:
                    pair=action[0]-100
                    indices=[(pair//9)*10+pair%9,(pair//9)*10+pair%9+1]
                else:
                    continue
                side=players.index(actor)
                values=[latest["shots"][side][i] for i in indices]
                outcome=("sunk" if any(v>=3 for v in values) else
                         "hit" if any(v==2 for v in values) else
                         "miss" if values and all(v==1 for v in values) else "incoming")
                board="incoming" if actor != viewer and viewer in players else "enemy"
            elif kind in ("tic-tac-toe","connect-four","open-word-tiles"):
                b=before["board"]
                a=after["board"]
                indices=[i for i,(x,y) in enumerate(zip(b,a)) if x!=y]
                outcome="placed"
            elif kind=="hexxagon":
                indices=[i for i,(x,y) in enumerate(zip(before["board"],after["board"])) if x!=y]
                outcome="captured"
            elif kind=="nim":
                indices=[i for i,(x,y) in enumerate(zip(before["piles"],after["piles"])) if x!=y]
                outcome="taken"
            elif kind=="world-conquest":
                indices=[i for i,(x,y) in enumerate(zip(
                    zip(before["owner"],before["armies"]),zip(after["owner"],after["armies"]))) if x!=y]
                captured=[i for i in indices if before["owner"][i]!=after["owner"][i]]
                changes=[{"region":i,"delta":after["armies"][i]-before["armies"][i],"captured":i in captured} for i in indices]
                effect={"changes":changes}
                if action[0] in (0x20,0x21) and len(action)==5:
                    source,target=action[1:3]
                    effect["route"]=[source,target]
                    loss=before["armies"][source]+before["armies"][target]-after["armies"][source]-after["armies"][target]
                    details.append(f"{loss} armies lost" if loss else "No armies lost")
                if captured:
                    from .games.world_conquest import TERRITORIES
                    details.append("Captured "+", ".join(TERRITORIES[i].name for i in captured))
                elif before["phase"]!=after["phase"]:
                    details.append(after["phase"].title()+" phase")
                outcome="captured" if captured else "played"
            elif kind=="poker":
                old_visible,new_visible=before.get("visible",0),after.get("visible",0)
                if before.get("hand")!=after.get("hand"): old_visible=0
                if new_visible>old_visible:
                    effect["reveal"]=list(range(old_visible,new_visible))
                    details.append(("Flop" if new_visible==3 else "Turn" if new_visible==4 else "River")+" revealed")
                pot_delta=after.get("pot",0)-before.get("pot",0)
                if pot_delta>0:
                    effect["chips"]=pot_delta
                    details.append(f"+{pot_delta} chips to pot")
                if after.get("last_pot",0) and after.get("phase") in ("between","showdown") and before.get("phase") not in ("between","showdown"):
                    amount=after["last_pot"]; winner=after.get("last_winner",-1)
                    effect["award"]=amount
                    details.append(f"{players[winner]} wins {amount} chips" if 0<=winner<len(players) else f"Split pot · {amount} chips")
                    outcome="award"
            elif kind=="uno":
                changes=[len(a)-len(b) for b,a in zip(before["hands"],after["hands"])]
                effect["draw"]=sum(max(0,n) for n in changes)
                effect["discard"]=before["discard"][-1]!=after["discard"][-1] or any(n<0 for n in changes)
                effect["color"]=before["color"]!=after["color"]
                for i,n in enumerate(changes):
                    if n>0: details.append(f"{players[i]} draws {n}")
                    if n<0 and len(after["hands"][i])==1:
                        details.append(f"{players[i]} · UNO!")
                        outcome="uno"
                if before["direction"]!=after["direction"]: details.append("Direction reversed")
                if effect["color"]: details.append("Color: "+game.colors[after["color"]])
            elif kind=="wayfarer":
                for i,(b,a) in enumerate(zip(before["scores"],after["scores"])):
                    if a>b: details.append(f"{players[i]} found {a-b} relic(s)")
                if after.get("gates",0)!=before.get("gates",0): details.append("Vault opened!")
                if after.get("inventory")!=before.get("inventory"): details.append("Inventory updated")
                if details: outcome="discovery"
            elif kind=="scorched-earth":
                # The existing trajectory animation handles this game.
                continue
            else:
                outcome="played"
            return {"revision":move["revision"],"actor":actor,
                    "description":game.describe_action(action),
                    "indices":indices[:16],"board":board,"outcome":outcome,
                    "kind":kind,"details":details,"effect":effect}
        except (ValueError,KeyError,IndexError,TypeError):
            continue
    return None
