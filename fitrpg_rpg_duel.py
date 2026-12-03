# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - POJEDYNKI (Beta 1.5, specyfikacja v3.0 rozdz. 4.6-4.8, 19, 24.11).

Turowa walka: maks. 8 rund, w każdej obaj gracze wybierają akcję (Atak, Mocny cios, Szybki atak, Obrona, Kontratak,
zdolność peta). Akcje są ujawniane razem, a oba telefony liczą ten sam wynik: wspólne ziarno z dwóch jednorazowych
liczb (nonce) i deterministyczny generator na każdą rundę. Statystyki przeciwnika telefon liczy SAM z przesłanych
definicji (wyposażenie, pet, premie drzewka) - przesłana moc bojowa nie jest brana na wiarę; wszystkie liczby są
sprawdzane (zakresy, katalog, limity). Wymieniane są tylko dane do walki: pseudonim, wygląd, wyposażenie, pet,
premie drzewka - bez historii treningów, masy ciała ani innych danych profilu.

Pojedynek nie zmienia XP, rekordów, ekwipunku ani petów. Wynik trafia do dziennika RPG jako zdarzenie „duel” (raz na
mecz); nagroda (tryb rankingowy): wygrana 30, przegrana 10, remis 15 monet, maks. 3 nagradzane walki dziennie i tylko
pierwsza walka dnia z tym samym przeciwnikiem.
"""
import copy
import hashlib
import random
import secrets

import fitrpg_rpg_balans as B
import fitrpg_rpg_items as I
import fitrpg_rpg_pets as P
import fitrpg_rpg_skills as SK
import fitrpg_rpg_storage as R

ACTIONS = ["atk", "heavy", "quick", "def", "counter", "pet"]
ACTION_NAMES = {"atk": "Atak", "heavy": "Mocny cios", "quick": "Szybki atak", "def": "Obrona", "counter": "Kontratak",
                "pet": "Zdolność peta"}
ACTION_INFO = {"atk": "zwykłe obrażenia", "heavy": "obrażenia ×1,45, ale przeciwnik ma +10 pp uniku",
               "quick": "obrażenia ×0,75 i +10 pp szansy krytycznej", "def": "nie atakujesz, otrzymujesz o 45% mniej",
               "counter": "na mocny cios: −35% obrażeń i kontra ×0,5; inaczej −20% obrażeń", "pet": ""}


# ------------------------------------------------------------------------------------------------
#  ZGODNOŚĆ I DANE GRACZA
# ------------------------------------------------------------------------------------------------
def catalog_hash():
    s = "|".join(sorted(I.DEFS)) + f"|{B.CATALOG_VERSION}|" + ",".join(B.PET_SPECIES)
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def snapshot(data, rpg, name):
    """Dane do walki (rozdz. 19.4) - bez historii, masy ciała i danych profilu."""
    st = R.state(rpg)
    eq = {slot: [it["def"], int(it["q"]), int(it.get("lvl", 0)), [[x["e"], round(float(x["v"]), 5)] for x in it.get("ench", [])]]
          for slot, it in R.equipped_map(rpg).items()}
    p = P.active(st)
    return dict(name=R.clean_name(name) or "Gracz", uid=R.h12("duel", rpg.get("uid", "")),
                cos={k: int((rpg.get("cosmetics") or {}).get(k, v)) for k, v in B.COSMETIC_DEFAULT.items()},
                eq=eq, pet=[p["species"], int(p["q"]), int(p["lvl"]), p["name"]] if p else None,
                tree=[[k, v] for k, v in SK.state(data, rpg)["bonus"]])


def hello(snap, mode="rank"):
    return dict(t="hello", p=B.DUEL_PROTOCOL, b=B.BALANCE_VERSION, c=catalog_hash(), n=secrets.token_hex(8),
                m="friend" if mode == "friend" else "rank", s=snap)


def _num(x, lo, hi, kind=float):
    v = kind(x)
    if not lo <= v <= hi:
        raise ValueError("liczba poza zakresem")
    return v


def validate_hello(h):
    """(True, czysty hello) albo (False, powód). Sprawdza wersje i każdą liczbę (rozdz. 19.2, 19.4)."""
    try:
        if not isinstance(h, dict) or h.get("t") != "hello":
            return False, "To nie jest kod pojedynku FitRPG."
        if h.get("p") != B.DUEL_PROTOCOL or h.get("b") != B.BALANCE_VERSION or h.get("c") != catalog_hash():
            return False, "Wymagana ta sama wersja gry - zaktualizujcie oba telefony do tej samej wersji beta."
        s = h.get("s") or {}
        out = dict(name=R.clean_name(s.get("name")) or "Gracz", uid=str(s.get("uid", ""))[:16], cos={}, eq={}, pet=None, tree=[])
        lims = dict(skin=len(B.SKIN_TONES), hairColor=len(B.HAIR_COLORS), hair=len(B.HAIR_STYLES), outfit=len(B.OUTFITS),
                    accent=len(B.ACCENTS))
        for k, n in lims.items():
            out["cos"][k] = _num((s.get("cos") or {}).get(k, 0), 0, n - 1, int)
        for slot, v in (s.get("eq") or {}).items():
            if slot not in B.SLOTS:
                raise ValueError("slot")
            did, q, lvl, ench = v
            d = I.DEFS[str(did)]
            if not I.slots_for(d) or (slot not in I.slots_for(d)):
                raise ValueError("slot przedmiotu")
            q = _num(q, 1, 6, int)
            if q not in d["qualities"]:
                raise ValueError("jakość")
            lvl = _num(lvl, 0, B.LEVEL_MAX, int)
            en = [dict(e=str(e), v=float(x)) for e, x in (ench or [])]
            if en and not I.enchant_valid(en, d["id"], q):
                raise ValueError("zaklęcia")
            out["eq"][slot] = [d["id"], q, lvl, [[x["e"], x["v"]] for x in en]]
        if s.get("pet"):
            sp, q, lvl, name = s["pet"]
            if sp not in B.PET_BONUS:
                raise ValueError("pet")
            out["pet"] = [sp, _num(q, 1, 6, int), _num(lvl, 0, B.PET_LEVEL_MAX, int), R.clean_name(name) or sp]
        for k, v in (s.get("tree") or []):
            if k not in B.TREE_CAPS:
                raise ValueError("drzewko")
            out["tree"].append([k, _num(v, 0, B.TREE_CAPS[k])])
        return True, dict(h, s=out, n=str(h.get("n", ""))[:32], m="friend" if h.get("m") == "friend" else "rank")
    except (ValueError, TypeError, KeyError):
        return False, "Dane przeciwnika są nieprawidłowe (uszkodzony kod albo inna wersja gry)."


# ------------------------------------------------------------------------------------------------
#  STATYSTYKI DO WALKI (liczone z definicji, rozdz. 4)
# ------------------------------------------------------------------------------------------------
def _stats(snap):
    eq = {s: {"def": v[0], "q": v[1], "lvl": v[2], "ench": [{"e": e, "v": x} for e, x in v[3]]} for s, v in snap["eq"].items()}
    pet = None
    if snap.get("pet"):
        sp, q, lvl, name = snap["pet"]
        pet = dict(name=name, species=sp, spname=P.INFO[sp]["name"], q=q, lvl=lvl, bonus=P.bonuses(sp, q, lvl))
    return I.char_stats(eq, pet, [tuple(x) for x in snap.get("tree") or []])


def fighter(snap):
    cs = _stats(snap)
    f, raw = cs["final"], cs["raw"]
    phys, elem_total = f["dpsPhys"], max(0.0, f["dps"] - f["dpsPhys"])
    sh = {"resFire": raw.get("dmgFire", 0.0), "resIce": raw.get("dmgIce", 0.0), "resPoison": raw.get("dmgPoison", 0.0),
          "resLight": raw.get("dmgLight", 0.0), "resMagic": raw.get("dmgMagic", 0.0)}
    for k in B.ELEM_RES:
        sh[k] += raw.get("dmgElem", 0.0) / 4
    tot = sum(max(0.0, v) for v in sh.values())
    elem = {k: elem_total * max(0.0, v) / tot for k, v in sh.items()} if tot > 0 and elem_total > 0 else {}
    return dict(hp=f["hp"], phys=phys, elem=elem, crit=f["crit"], critDmg=f["critDmg"], dodge=f["dodge"], block=f["block"],
                blockRed=f["blockRed"], armor=f["armor"], res={k: f[k] for k in B.RES_KEYS}, lifesteal=f["lifesteal"],
                cp=f["cp"], dps=f["dps"], pet=snap["pet"][0] if snap.get("pet") else None)


def cp_of(snap):
    return fighter(snap)["cp"]


# ------------------------------------------------------------------------------------------------
#  WALKA
# ------------------------------------------------------------------------------------------------
def match_id(nonce_a, nonce_b):
    return hashlib.sha1(f"{nonce_a}|{nonce_b}|{B.DUEL_PROTOCOL}".encode("utf-8")).hexdigest()[:16]


def new_match(hello_a, hello_b, mode=None):
    """Gracz 0 = zakładający pojedynek (A), 1 = dołączający (B). Tryb wybiera A."""
    fa, fb = fighter(hello_a["s"]), fighter(hello_b["s"])
    mid = match_id(hello_a["n"], hello_b["n"])
    return dict(v=B.DUEL_PROTOCOL, id=mid, seed=int(hashlib.sha256(mid.encode()).hexdigest()[:15], 16),
                mode=mode or hello_a.get("m", "rank"), snaps=[hello_a["s"], hello_b["s"]],
                max=[round(fa["hp"], 3), round(fb["hp"], 3)], hp=[round(fa["hp"], 3), round(fb["hp"], 3)],
                cd=[0, 0], shield=[0.0, 0.0], slow=[0, 0], feint=[0, 0], r=0, done=False, winner=None, log=[])


def available(state, side):
    s = state["snaps"][side]
    return [a for a in ACTIONS if a != "pet" or (s.get("pet") and state["cd"][side] == 0)]


def _plan(act, species):
    p = dict(mult=0.0, crit=0.0, ign=0.0, fire=0.0, heal=0.0, shield=0.0, red=0.0)
    if act in B.DUEL_MULT:
        p["mult"] = B.DUEL_MULT[act]
        if act == "quick":
            p["crit"] = B.DUEL_QUICK_CRIT
    elif act == "def":
        p["red"] = B.DUEL_DEFEND
    elif act == "pet":
        p.update({"P01": dict(mult=1.20, crit=0.20), "P02": dict(red=0.25, shield=0.04), "P03": dict(mult=1.30),
                  "P04": dict(mult=0.80), "P05": dict(mult=1.45), "P06": dict(heal=0.05, mult=0.50), "P07": dict(heal=0.07),
                  "P08": dict(mult=1.25, ign=0.20), "P09": dict(mult=1.20, fire=0.12)}[species])
    return p


def _strike(rng, X, Y, mult, crit_bonus, dodge_bonus, ign, fire):
    r_dodge, r_var, r_crit, r_block = rng.random(), rng.random(), rng.random(), rng.random()
    if r_dodge < min(B.DUEL_DODGE_MAX, Y["dodge"] + dodge_bonus):
        return dict(dmg=0.0, dodge=True, crit=False, block=False)
    lo, hi = B.DUEL_HIT_SPREAD
    crit = r_crit < min(B.DUEL_CRIT_MAX, X["crit"] + crit_bonus)
    k = mult * (lo + (hi - lo) * r_var) * (X["critDmg"] if crit else 1.0)
    a = Y["armor"] * (1 - ign)
    armor_red = min(B.ARMOR_RED_MAX, B.ARMOR_RED_MAX * a / (a + B.ARMOR_RED_K)) if a > 0 else 0.0
    cap = B.CAPS["totalRed"]
    dmg = X["phys"] * k * (1 - min(cap, 1 - (1 - armor_red) * (1 - max(0.0, Y["res"]["resPhys"]))))
    for rk, v in X["elem"].items():
        dmg += v * k * (1 - min(cap, max(0.0, Y["res"][rk])))
    if fire:
        dmg += X["phys"] * fire * k * (1 - min(cap, max(0.0, Y["res"]["resFire"])))
    block = Y["block"] > 0 and r_block < Y["block"]
    if block:
        dmg *= 1 - Y["blockRed"]
    return dict(dmg=dmg, dodge=False, crit=crit, block=block)


def resolve(state, act_a, act_b):
    """Jedna runda: obie akcje naraz. Nieprawidłowa / niedostępna akcja albo brak wyboru = Obrona."""
    s = copy.deepcopy(state)
    if s["done"]:
        return s
    F = [fighter(s["snaps"][0]), fighter(s["snaps"][1])]
    acts = [a if a in available(s, i) else "def" for i, a in enumerate((act_a, act_b))]
    rng = random.Random(f"{s['seed']}:{s['r']}")
    plans = [_plan(acts[i], F[i]["pet"]) for i in (0, 1)]
    slow, s["slow"] = list(s["slow"]), [0, 0]
    out = [dict(act=acts[i], hit=None, counter=None, taken=0.0, heal=0.0) for i in (0, 1)]
    dmg, dealt = [0.0, 0.0], [0.0, 0.0]
    for i in (0, 1):                                     # tarcza Wiernej osłony działa już w tej rundzie
        s["shield"][i] += plans[i]["shield"] * s["max"][i]
    for i in (0, 1):
        j, p = 1 - i, plans[i]
        if p["mult"] <= 0:
            continue
        hit = _strike(rng, F[i], F[j], p["mult"] * (0.9 if slow[i] else 1.0), p["crit"],
                      (B.DUEL_HEAVY_DODGE if acts[i] == "heavy" else 0.0) + (0.20 if s["feint"][j] else 0.0), p["ign"], p["fire"])
        s["feint"][j] = 0                                # Zwód działa do najbliższego otrzymanego ataku
        red = plans[j]["red"]
        if acts[j] == "counter":
            red = B.DUEL_COUNTER_RED if acts[i] == "heavy" else B.DUEL_COUNTER_ELSE
        hit["dmg"] *= 1 - red
        dmg[j] += hit["dmg"]
        dealt[i] += hit["dmg"]
        out[i]["hit"] = hit
    for j in (0, 1):                                     # kontratak na mocny cios
        i = 1 - j
        if acts[j] == "counter" and acts[i] == "heavy":
            hit = _strike(rng, F[j], F[i], B.DUEL_COUNTER_HIT, 0.0, 0.0, 0.0, 0.0)
            dmg[i] += hit["dmg"]
            dealt[j] += hit["dmg"]
            out[j]["counter"] = hit
    for i in (0, 1):
        d = dmg[i]
        if s["shield"][i] > 0:
            a = min(s["shield"][i], d)
            s["shield"][i] -= a
            d -= a
        s["hp"][i] -= d
        out[i]["taken"] = round(d, 2)
    for i in (0, 1):
        if s["hp"][i] > 0:
            heal = plans[i]["heal"] * s["max"][i] + F[i]["lifesteal"] * dealt[i]
            if heal > 0:
                before = s["hp"][i]
                s["hp"][i] = min(s["max"][i], s["hp"][i] + heal)
                out[i]["heal"] = round(s["hp"][i] - before, 2)
        if acts[i] == "pet":
            sp = F[i]["pet"]
            s["cd"][i] = B.PET_ABILITY[sp][2]
            if sp == "P03":
                s["slow"][1 - i] = 1                     # Szarża: przeciwnik wolniejszy w następnej rundzie
            if sp == "P04":
                s["feint"][i] = 1
    s["cd"] = [max(0, c - 1) for c in s["cd"]]
    s["hp"] = [round(x, 3) for x in s["hp"]]
    s["shield"] = [round(x, 3) for x in s["shield"]]
    s["r"] += 1
    s["log"].append(dict(r=s["r"], out=out, hp=list(s["hp"])))
    if min(s["hp"]) <= 0 or s["r"] >= B.DUEL_ROUNDS:
        s["done"] = True
        s["winner"] = _winner(s)
    return s


def _winner(s):
    ra, rb = (max(0.0, s["hp"][i]) / s["max"][i] for i in (0, 1))
    if s["hp"][0] <= 0 and s["hp"][1] <= 0:
        return None
    if s["hp"][1] <= 0:
        return 0
    if s["hp"][0] <= 0:
        return 1
    if abs(ra - rb) < 1e-9:
        return None
    return 0 if ra > rb else 1


def result_for(state, side):
    if state["winner"] is None:
        return "draw"
    return "win" if state["winner"] == side else "loss"


def bot_action(state, side):
    """Ruch przeciwnika w walce treningowej (z cieniem) - losowy, ale powtarzalny."""
    rng = random.Random(f"{state['seed']}:bot:{state['r']}")
    opts = available(state, side)
    w = {"atk": 30, "heavy": 20, "quick": 15, "def": 12, "counter": 10, "pet": 18}
    return rng.choices(opts, [w[a] for a in opts])[0]


# ------------------------------------------------------------------------------------------------
#  TRYB QR (rozdz. 19.3): zobowiązanie do akcji - przeciwnik nie widzi ruchu przed wybraniem swojego
# ------------------------------------------------------------------------------------------------
def commit(action, salt):
    return hashlib.sha256(f"{action}|{salt}".encode("utf-8")).hexdigest()[:16]


def new_salt():
    return secrets.token_hex(6)


# ------------------------------------------------------------------------------------------------
#  WYNIK I HISTORIA (rozdz. 19.6)
# ------------------------------------------------------------------------------------------------
def finish(rpg, state, side, now=None):
    """Zapis wyniku w dzienniku RPG (raz na mecz). Walka treningowa (tryb „bot”) też trafia do historii, bez nagrody."""
    if not state.get("done"):
        return False, "Pojedynek jeszcze trwa."
    opp = state["snaps"][1 - side]
    at = now or R.now_iso()
    ev = dict(t="duel", id="du:" + state["id"], mode=state.get("mode", "rank"), result=result_for(state, side),
              side=side, opp=opp.get("uid", ""), oname=opp.get("name", ""), day=at[:10], rounds=state["r"],
              hp=[round(max(0.0, state["hp"][i]) / state["max"][i], 3) for i in (0, 1)], seed=state["seed"],
              acts=[[x["out"][0]["act"], x["out"][1]["act"]] for x in state["log"]], proto=B.DUEL_PROTOCOL, at=at)
    if not R.add_event(rpg, ev):
        return False, "Ten pojedynek jest już zapisany."
    return True, next(d for d in R.state(rpg)["duels"] if d["id"] == ev["id"])


def history(rpg, limit=30):
    ds = sorted(R.state(rpg)["duels"], key=lambda d: d.get("at", ""), reverse=True)
    rank = {}
    for d in ds:
        if d.get("mode") == "bot":
            continue
        x = rank.setdefault(d.get("opp", ""), dict(name=d.get("oname", ""), win=0, loss=0, draw=0))
        x[d["result"]] = x.get(d["result"], 0) + 1
    return ds[:limit], sorted(rank.values(), key=lambda x: (-x["win"], x["loss"], x["name"]))


def rewarded_today(rpg, day):
    return sum(1 for d in R.state(rpg)["duels"] if d.get("day") == day and d.get("coins"))
