"""Compact, deterministic public-information table games."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256

class TableGame:
    api_version = 1
    min_players = 2
    max_players = 4
    ui_clients = ("desktop", "web")
    def roster(self, players):
        if not self.min_players <= len(players) <= self.max_players or len(set(players)) != len(players):
            raise ValueError("invalid roster")
    def validate_roster(self, state, players):
        self.roster(players)
        if state["n"] != len(players):
            raise ValueError("roster mismatch")
    def current_player(self, state, players):
        return None if state["finished"] else players[state["turn"]]
    def check(self, state, players, actor):
        self.validate_roster(state, players)
        if actor != self.current_player(state, players):
            raise ValueError("not your turn")
    def view(self, s, players, title, lines, choices, **extra):
        return dict(kind="table-game", title=title, lines=lines, choices=choices,
                    turn=self.current_player(s, players), players=list(players),
                    winner=players[s["winner"]] if s["winner"] >= 0 else None,
                    draw=s["finished"] and s["winner"] < 0, **extra)

class DotsGame(TableGame):
    game_id = 14
    key = "dots-and-boxes"
    name = "Dots and Boxes"
    # 4x4 dots, 3x3 boxes; horizontal edges 0..11, vertical 12..23.
    boxes = tuple((r*3+c,(r+1)*3+c,12+r*4+c,12+r*4+c+1)
                  for r in range(3) for c in range(3))
    def new_state(self, players):
        self.roster(players)
        return dict(n=len(players), turn=0, edges=[0]*24, owners=[0]*9, finished=False, winner=-1)
    def apply_action(self, state, players, actor, action):
        self.check(state, players, actor)
        if len(action)!=1 or action[0]>=24 or state["edges"][action[0]]:
            raise ValueError("choose an unused edge")
        s=deepcopy(state); p=s["turn"]+1; s["edges"][action[0]]=p
        earned=False
        for i, edges in enumerate(self.boxes):
            if not s["owners"][i] and all(s["edges"][e] for e in edges):
                s["owners"][i]=p; earned=True
        if not earned: s["turn"]=(s["turn"]+1)%s["n"]
        s["finished"]=all(s["edges"])
        scores=[s["owners"].count(i+1) for i in range(s["n"])]
        if s["finished"] and scores.count(max(scores))==1: s["winner"]=scores.index(max(scores))
        return s
    def encode_state(self,s):
        return bytes([s["n"],s["turn"],*s["edges"],*s["owners"]])
    def decode_state(self,b):
        if len(b)!=35 or not 2<=b[0]<=4 or b[1]>=b[0] or any(v>b[0] for v in b[2:]):
            raise ValueError("invalid dots state")
        edges=list(b[2:26]); owners=list(b[26:]); n=b[0]
        if any(bool(o)!=all(edges[e] for e in box) for o,box in zip(owners,self.boxes)):
            raise ValueError("inconsistent boxes")
        scores=[owners.count(i+1) for i in range(n)]; done=all(edges)
        return dict(n=n,turn=b[1],edges=edges,owners=owners,finished=done,
                    winner=scores.index(max(scores)) if done and scores.count(max(scores))==1 else -1)
    def describe_action(self,a):
        if len(a)!=1 or a[0]>=24: raise ValueError("invalid edge")
        return f"draw edge {a[0]+1}"
    def view_model(self,s,players):
        cells=[dict(row=r,col=c,label="•",action=None) for r in range(0,7,2) for c in range(0,7,2)]
        for i,v in enumerate(s["edges"]):
            r,c=divmod(i,3) if i<12 else divmod(i-12,4)
            horizontal=i<12
            cells.append(dict(row=2*r+(not horizontal),col=2*c+horizontal,
                label=("━" if horizontal else "┃") if v else ("┄" if horizontal else "┆"),
                owner=v,action=None if v else [i]))
        for i,v in enumerate(s["owners"]):
            r,c=divmod(i,3); cells.append(dict(row=2*r+1,col=2*c+1,label=str(v) if v else "",owner=v,action=None))
        return self.view(s,players,self.name,[f"{i+1}. {p}: {s['owners'].count(i+1)} boxes" for i,p in enumerate(players)],[],cells=cells)

def deck_order(players, size, tag):
    # Public reproducible setup; no claim of concealed cards or unpredictable deal.
    seed=(tag+"|"+"|".join(players)).encode()
    return sorted(range(size),key=lambda i:sha256(seed+bytes([i])).digest())

class UnoGame(TableGame):
    game_id=15
    key="uno"
    name="UNO"
    ui_clients=("desktop","tui","web")
    # 56 unique cards: each color 0..9, skip, reverse, draw two; four wilds.
    colors=("Red","Yellow","Green","Blue")
    @classmethod
    def label(cls,c):
        if c>=52: return "Wild"
        return cls.colors[c//13]+" "+(str(c%13) if c%13<10 else ("Skip","Reverse","+2")[c%13-10])
    def new_state(self,players):
        self.roster(players); deck=deck_order(players,56,"uno-v1")
        hands=[deck[i*7:(i+1)*7] for i in range(len(players))]
        deck=deck[len(players)*7:]; top=next(c for c in deck if c<52 and c%13<10); deck.remove(top)
        return dict(n=len(players),turn=0,direction=1,color=top//13,hands=hands,deck=deck,discard=[top],finished=False,winner=-1)
    def legal(self,s,c):
        top=s["discard"][-1]
        return c>=52 or c//13==s["color"] or (top<52 and c%13==top%13)
    def draw(self,s,p,count):
        for _ in range(count):
            if not s["deck"] and len(s["discard"])>1:
                s["deck"]=s["discard"][:-1]; s["discard"]=s["discard"][-1:]
            if s["deck"]: s["hands"][p].append(s["deck"].pop(0))
    def apply_action(self,state,players,actor,a):
        self.check(state,players,actor); s=deepcopy(state); p=s["turn"]; n=s["n"]; step=1
        if a==b"\xff":
            self.draw(s,p,1)
        elif len(a) in (1,2) and a[0] in s["hands"][p] and self.legal(s,a[0]):
            c=a[0]
            if c>=52:
                if len(a)!=2 or a[1]>=4: raise ValueError("choose wild color")
                s["color"]=a[1]
            else:
                if len(a)!=1: raise ValueError("unexpected color")
                s["color"]=c//13
                if c%13==10: step=2
                if c%13==11:
                    s["direction"]*=-1
                    if n==2: step=2
                if c%13==12:
                    self.draw(s,(p+s["direction"])%n,2); step=2
            s["hands"][p].remove(c); s["discard"].append(c)
            if not s["hands"][p]: s["winner"]=p; s["finished"]=True
        else: raise ValueError("illegal card")
        s["turn"]=(p+s["direction"]*step)%n
        return s
    def encode_state(self,s):
        groups=[*s["hands"],s["deck"],s["discard"]]
        return bytes([s["n"],s["turn"],int(s["direction"]==1),s["color"],*(v for group in groups for v in (len(group),*group))])
    def decode_state(self,b):
        if len(b)<4 or not 2<=b[0]<=4 or b[1]>=b[0] or b[2]>1 or b[3]>3: raise ValueError("invalid UNO header")
        n,t,d,c=b[:4]; groups=[]; pos=4
        for _ in range(n+2):
            if pos>=len(b): raise ValueError("truncated UNO state")
            size=b[pos]; pos+=1; groups.append(list(b[pos:pos+size])); pos+=size
        if pos!=len(b) or sorted(v for g in groups for v in g)!=list(range(56)) or not groups[-1]: raise ValueError("invalid card inventory")
        winners=[i for i,h in enumerate(groups[:n]) if not h]
        if len(winners)>1 or (groups[-1][-1]<52 and c!=groups[-1][-1]//13): raise ValueError("invalid UNO result")
        return dict(n=n,turn=t,direction=1 if d else -1,color=c,hands=groups[:n],deck=groups[-2],discard=groups[-1],finished=bool(winners),winner=winners[0] if winners else -1)
    def describe_action(self,a):
        if a==b"\xff": return "draw and pass"
        if len(a)==1 and a[0]<52: return "play "+self.label(a[0])
        if len(a)==2 and 52<=a[0]<56 and a[1]<4: return "wild: "+self.colors[a[1]]
        raise ValueError("invalid card action")
    def view_model(self,s,players):
        # Presentation only: the on-wire inventory remains explicit and public.
        # Each frontend chooses its local hand and renders other seats as backs.
        top=s["discard"][-1]
        seats=[]
        for i,hand in enumerate(s["hands"]):
            cards=[dict(card_id=c,label=self.label(c),
                        face=(str(c%13) if c%13<10 else ("Skip","Reverse","+2")[c%13-10]) if c<52 else "WILD",
                        color=self.colors[c//13].lower() if c<52 else "wild",
                        playable=self.legal(s,c),
                        action=[c] if c<52 else None) for c in hand]
            seats.append(dict(player=players[i],cards=cards,count=len(hand),
                              uno=len(hand)==1,done=len(hand)==0))
        top_card=dict(label=self.label(top),
                      face=(str(top%13) if top%13<10 else ("Skip","Reverse","+2")[top%13-10]) if top<52 else "WILD",
                      color=self.colors[top//13].lower() if top<52 else "wild",
                      card_id=top)
        lines=[f"Discard: {top_card['label']} · Color {self.colors[s['color']]} · Deck {len(s['deck'])}",
               "Your hand only · opponents' cards are face-down on screen"]
        choices=[]
        if not s["finished"]:
            for c in s["hands"][s["turn"]]:
                if self.legal(s,c):
                    choices.extend([dict(label=self.label(c)+" → "+color,action=[c,j])
                                    for j,color in enumerate(self.colors)] if c>=52 else
                                   [dict(label=self.label(c),action=[c])])
            choices.append(dict(label="Draw & pass",action=[255]))
        return self.view(s,players,self.name,lines,choices,
                         uno=dict(hands=seats,top=top_card,color=self.colors[s["color"]].lower(),
                                  colors=[c.lower() for c in self.colors],
                                  direction=s["direction"],deck_count=len(s["deck"]),
                                  discard_count=len(s["discard"]),turn_index=s["turn"],
                                  phase="winner" if s["finished"] else "play"))

class PokerGame(TableGame):
    game_id=16
    ui_clients=("desktop","tui","web")
    key="poker"
    name="Poker"
    ranks=("2","3","4","5","6","7","8","9","10","J","Q","K","A")
    @classmethod
    def label(cls,c): return cls.ranks[c%13]+"♣♦♥♠"[c//13]
    @staticmethod
    def rank(hand):
        r=[c%13+2 for c in hand]; counts=Counter(r)
        ordered=sorted(((n,v) for v,n in counts.items()),reverse=True)
        flush=len({c//13 for c in hand})==1
        unique=sorted(counts)
        straight=5 if unique==[2,3,4,5,14] else max(unique) if len(unique)==5 and max(unique)-min(unique)==4 else 0
        if flush and straight: return (8,straight)
        if ordered[0][0]==4: return (7,ordered[0][1],ordered[1][1])
        if [n for n,v in ordered]==[3,2]: return (6,ordered[0][1],ordered[1][1])
        if flush: return (5,*sorted(r,reverse=True))
        if straight: return (4,straight)
        category=3 if ordered[0][0]==3 else 2 if [n for n,v in ordered]==[2,2,1] else 1 if ordered[0][0]==2 else 0
        return (category,*(v for n,v in ordered))
    def new_state(self,players):
        self.roster(players); deck=deck_order(players,52,"poker-v1")
        n=len(players)
        return dict(n=n,turn=0,hands=[deck[i*5:i*5+5] for i in range(n)],deck=deck[n*5:],discard=[],finished=False,winner=-1)
    def new_session_deal(self,players,seed):
        state=self.new_state(players)
        deck=deck_order(players,52,f"poker-v1-{seed}")
        n=len(players)
        state.update(hands=[deck[i*5:i*5+5] for i in range(n)],deck=deck[n*5:])
        return state
    HAND_NAMES=("High card","One pair","Two pair","Three of a kind","Straight",
                "Flush","Full house","Four of a kind","Straight flush")
    @classmethod
    def hand_name(cls,hand):
        return cls.HAND_NAMES[cls.rank(hand)[0]]
    def result(self,s):
        if s["finished"]:
            ranks=[self.rank(h) for h in s["hands"]]
            s["winner"]=ranks.index(max(ranks)) if ranks.count(max(ranks))==1 else -1
        return s
    def apply_action(self,state,players,actor,a):
        from . import poker_tournament as tournament
        if "variant" in state:
            from . import poker_holdem
            return poker_holdem.apply(self,state,players,actor,a)
        if "limit" in state:
            return tournament.apply(self,state,players,actor,a)
        self.check(state,players,actor)
        if len(a)==1 and a[0] in tournament.LIMITS:
            return tournament.initial(self,state,players,tournament.LIMITS[a[0]])
        if len(a)!=1 or a[0]>=32 or a[0].bit_count()>3: raise ValueError("discard at most three cards")
        s=deepcopy(state); h=s["hands"][s["turn"]]
        for i in range(5):
            if a[0]&(1<<i): s["discard"].append(h[i]); h[i]=s["deck"].pop(0)
        s["turn"]+=1
        s["finished"]=s["turn"]==s["n"]
        return self.result(s)
    def encode_state(self,s):
        if "variant" in s:
            from . import poker_holdem
            return poker_holdem.encode(s)
        if "limit" in s:
            from . import poker_tournament
            return poker_tournament.encode(s)
        return bytes([s["n"],s["turn"],len(s["discard"]),*(c for h in s["hands"] for c in h),*s["discard"],*s["deck"]])
    def decode_state(self,b):
        if b and b[0] in (0xA3,0xA4):
            from . import poker_holdem
            return poker_holdem.decode(b)
        if b and b[0]==0xA2:
            from . import poker_tournament
            return poker_tournament.decode(b)
        if len(b)!=55 or not 2<=b[0]<=4 or b[1]>b[0] or b[2]>3*b[1] or sorted(b[3:])!=list(range(52)): raise ValueError("invalid poker state")
        n,t,d=b[:3]; end=3+5*n
        return self.result(dict(n=n,turn=t,hands=[list(b[3+i*5:8+i*5]) for i in range(n)],discard=list(b[end:end+d]),deck=list(b[end+d:]),finished=t==n,winner=-1))
    def describe_action(self,a):
        from . import poker_tournament as tournament
        if len(a)==1:
            if a[0] in tournament.LIMITS:
                return "start "+(str(tournament.LIMITS[a[0]])+"-hand match" if tournament.LIMITS[a[0]] else "unlimited match")
            label=tournament.describe(a[0])
            if label: return label
        if len(a)!=1 or a[0]>=32 or a[0].bit_count()>3: raise ValueError("invalid draw")
        return "stand pat" if not a[0] else "replace "+", ".join(str(i+1) for i in range(5) if a[0]&(1<<i))
    def view_model(self,s,players):
        # Every card remains an ordinary readable protocol byte. Only the
        # screen presentation conceals opponents' private cards.
        from . import poker_holdem
        community = s.get("board", [])
        is_shared = "variant" in s
        visible = s.get("visible", 0)
        # Older saves marked all five cards visible after any fold. Never
        # show community cards for streets the table never reached.
        if is_shared and s["folded"]:
            visible = min(visible,(0,3,4,5,5)[s["street"]])
        hands=[]
        for player, hand in zip(players,s["hands"]):
            cards=[]
            for card in hand:
                label=self.label(card)
                cards.append(dict(value=label[:-1],suit=label[-1],
                                  color="red" if card//13 in (1,2) else "black",
                                  card_id=card))
            hands.append(dict(player=player,cards=cards,count=len(cards),
                              hand_name=(self.HAND_NAMES[poker_holdem.best_rank(
                                  self, hand, community[:visible], s["variant"])[0]]
                                  if visible >= 3 else
                                  "No showdown" if s["folded"] else "Waiting for flop")
                              if is_shared else self.hand_name(hand)))
        lines=["FIVE-CARD DRAW  ·  ONE DRAW EACH  ·  BEST HAND WINS",
               "Choose up to three cards to replace, or stand pat.",
               "Opponents' cards are face-down on screen."]
        choices=[] if is_shared or s["finished"] else [
            dict(label=self.describe_action(bytes([mask])),action=[mask])
            for mask in range(32) if mask.bit_count()<=3]
        data=dict(hands=hands,deck_count=len(s["deck"]),discard_count=len(s.get("discard",[])),
                  phase="showdown" if s["finished"] else "draw",
                  turn_index=s["turn"],max_discards=3)
        from . import poker_tournament as tournament
        if "limit" in s:
            if is_shared:
                data["variant"] = s["variant"]
                data["board"] = [dict(value=self.label(c)[:-1],suit=self.label(c)[-1],
                                      color="red" if c//13 in (1,2) else "black",
                                      card_id=c) for c in community[:visible]]
                data["board_count"] = visible
                data["phase"] = s["phase"]
                street_names = ("Pre-flop","Flop","Turn","River","Showdown")
                if s["folded"]:
                    data["street"] = "Folded " + street_names[min(s["street"],4)].lower()
                elif s["phase"] in ("between","showdown"):
                    data["street"] = ("All-in showdown" if s["street"]<4
                                      else "Showdown")
                else:
                    data["street"] = street_names[min(s["street"],4)]
                data["max_discards"] = 0
            data.update(phase=s["phase"],hand=s["hand"],limit=s["limit"],pot=s["pot"],
                        stacks=s["stacks"],last_pot=s["last_pot"],
                        last_winner=players[s["last_winner"]] if s["last_winner"]>=0 else None,
                        folded=bool(s["folded"]))
            data["match_status"]=f"Hand {s['hand']} / {s['limit'] or '∞'} · Pot {s['pot']} chips"
            data["stack_status"]=" · ".join(f"{p}: {chips} chips" for p,chips in zip(players,s["stacks"]))
            data["hand_result"]=(f"{data['last_winner']} wins {s['last_pot']} chips"
                                 if data["last_winner"] else f"Split pot · {s['last_pot']} chips") if s["last_pot"] else ""
            if is_shared and s["folded"] and s["last_winner"]>=0:
                data["hand_result"] += f" · {players[1-s['last_winner']]} folded"
            data["phase_label"]=("HAND OVER" if s["phase"]=="between" else
                                 "MATCH COMPLETE" if s["phase"]=="showdown" else s["phase"].upper())
            data["controls"]=tournament.choices(s)
            if s["phase"]!="draw": choices=data["controls"]
            lines=[data["match_status"],data["stack_status"],data["hand_result"]]
        elif s["n"]==2 and s["turn"]==0 and not s["finished"]:
            data["controls"]=[dict(label=label,action=[code]) for code,label in
                              ((32,"5 hands"),(33,"10 hands"),(34,"Unlimited"))]
            choices+=data["controls"]
        return self.view(s,players,self.name,lines,choices,poker=data)
