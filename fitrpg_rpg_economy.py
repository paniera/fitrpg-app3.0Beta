# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - NAGRODY RPG I HANDEL (specyfikacja v3.0, rozdz. 10, 11, 13.4, 22.9).

sync_rewards(data) - jedno wywołanie po każdej zmianie historii (zapis ćwiczenia, dungeon, zadania, cofnięcie,
połączenie danych). Przegląda wpisy od chwili aktywacji RPG i dla każdego, który nie ma jeszcze nagrody, tworzy ją
deterministycznie (ziarno = profil RPG + eid wpisu), a nagrody wpisów, które zniknęły z historii, cofa (o ile są
nienaruszone). Nie zmienia XP ani niczego w dotychczasowych danych - czyta tylko XP serii zapisane we wpisie.

Źródła nagród:
  wpis ćwiczenia (także etap dungeonu)  -> tylko monety: floor(XP serii / 12) x 0,8-1,2 (+ wkład w wyklucie jajek),
  nagroda za zadanie (wpis w historii)  -> monety + 1-4 surowce maks. Q3 (+ 0,5% na jajko, raz dziennie),
  ukończenie dungeonu (wpis w historii) -> monety, surowce, szansa na wyposażenie, skarb, Uranit, esencję, jajko;
                                           pierwszy dungeon od aktywacji - gwarantowane jajko Q1,
  dzień treningowy przy regularności x1.20 -> 5 kryształów raz na dzień (Beta 1.3, rozdz. 15.1, 31.3).
Od Bety 1.4 nagroda za wpis, zadanie i dungeon niesie też XP aktywnego peta (pole "petxp", rozdz. 13.7).
"""
import bisect
import math
import random
import secrets
from datetime import date, timedelta

import fitrpg_core as C
import fitrpg_rpg_balans as B
import fitrpg_rpg_items as I
import fitrpg_rpg_katalog as K
import fitrpg_rpg_pets as P
import fitrpg_rpg_storage as R


# ------------------------------------------------------------------------------------------------
#  LOSOWANIA
# ------------------------------------------------------------------------------------------------
def pick_q(rng, table):
    """Jakość z rozkładu [p(Q1), p(Q2), ...] (jedno losowanie)."""
    x, acc = rng.random(), 0.0
    for i, p in enumerate(table):
        acc += p
        if x < acc:
            return i + 1
    return max(i + 1 for i, p in enumerate(table) if p > 0)


STANDARD_MATS = [d["id"] for d in I.DEFS.values() if d["category"] == "material" and d["id"] != "mat_URANIT"]
TREASURE_DEFS = [d["id"] for d in I.DEFS.values() if d["category"] == "treasure"]


def _recipe_demand():
    """v3.0 Beta 1.2: zapotrzebowanie receptur - ile jednostek danego surowca potrzebuje ulepszenie poziomu wszystkich
    definicji wyposażenia (materiały główne wg proporcji, pomocniczy wg sup_base). Waga losowania surowca z łupu."""
    w = {}
    for d in I.DEFS.values():
        r = d.get("recipe")
        if not r:
            continue
        for m, ratio in r["primary"]:
            w["mat_" + m] = w.get("mat_" + m, 0.0) + ratio * r["units"]
        w["mat_" + r["support"]] = w.get("mat_" + r["support"], 0.0) + B.SMITH_LEVEL["sup_base"] * r["units"]
    keys = sorted(k for k in w if k in I.DEFS)
    return keys, [w[k] for k in keys]


RECIPE_MATS, RECIPE_WEIGHTS = _recipe_demand()


def pick_material(rng):
    """Jedna jednostka zwykłego surowca: MAT_RECIPE_SHARE wg zapotrzebowania receptur, reszta równo ze wszystkich."""
    if rng.random() < B.MAT_RECIPE_SHARE:
        return rng.choices(RECIPE_MATS, RECIPE_WEIGHTS)[0]
    return rng.choice(STANDARD_MATS)


def gear_needs(st):
    """Składniki następnego ulepszenia założonego wyposażenia: [((surowiec, jakość), potrzeba, brakuje)] w stałej
    kolejności slotów (bez Uranitu - ten wypada osobno). st["have"] (symulacja w trybie developerskim) zastępuje
    stosy z dziennika."""
    have = st["have"] if "have" in st else R.stacks(st)
    need = {}
    for slot in B.SLOTS:
        it = st["items"].get(st["equipment"].get(slot))
        if not it:
            continue
        cost = I.upgrade_cost(it["def"], it["q"], it.get("lvl", 0))
        if not cost or cost["kind"] == "max":
            continue
        for m, q, n in cost["mats"]:
            k = ("mat_" + m, int(q))
            need[k] = need.get(k, 0) + int(n)
    return [(k, n, max(0, n - have.get(k, 0))) for k, n in need.items()]


def _gear_mat(rng, st, src, tier):
    """Porcja surowca dla założonego wyposażenia (dungeon): losowanie ważone tym, czego brakuje (gdy niczego nie brakuje
    - tym, co jest potrzebne). None, gdy nic nie jest założone albo wszystko ma najwyższy poziom i jakość."""
    if rng.random() >= B.DG_GEAR_MAT_CHANCE[tier]:
        return None
    needs = gear_needs(st)
    if not needs:
        return None
    miss = [x for x in needs if x[2] > 0]
    pool, weights = (miss, [x[2] for x in miss]) if miss else (needs, [x[1] for x in needs])
    (mid, q), _, _ = rng.choices(pool, weights)[0]
    return {"lot": "lt-" + R.h12(src, "gear"), "def": mid, "q": q, "n": rng.randint(*B.DG_GEAR_MAT_COUNT[tier]),
            "gear": True}
_BY_SLOT = {}
for _d in I.DEFS.values():
    if I.is_equipment(_d):
        _BY_SLOT.setdefault((_d["category"], _d.get("slot")), []).append(_d["id"])


def pick_equipment(rng):
    """Rodzaj wyposażenia wg wag (zbroja 35%, broń 30%, biżuteria 20%, lewa ręka 15%), potem slot i definicja."""
    x, acc, cat = rng.random(), 0.0, "armor"
    for c, w in B.EQUIP_TYPE_WEIGHTS:
        acc += w
        if x < acc:
            cat = c
            break
    slots = sorted(s for (c, s) in _BY_SLOT if c == cat)
    slot = rng.choice(slots)
    return rng.choice(sorted(_BY_SLOT[(cat, slot)]))


def _band(x, table):
    """Pasmo mocy rzutu (1-4) z jednej liczby losowej x i rozkładu [niska, średnia, wysoka, maks.]."""
    acc = 0.0
    for i, p in enumerate(table):
        acc += p
        if x < acc:
            return i + 1
    return max(i + 1 for i, p in enumerate(table) if p > 0)


def roll_enchants(rng, def_id, q, essences=1, at_least_one=False):
    """Zaklęcia (rozdz. 14.3-14.5): liczba 0-3 wg 5/70/20/5% (dla zaklętego łupu - co najmniej 1), rodzaj z puli slotu
    (bez powtórzeń), wartość z zakresu JAKOŚCI przedmiotu (poziom nie ma wpływu), znak dodatni 75%.
    Moc rzutu (niska / średnia / wysoka / maks.) wg liczby esencji - tylko dla zaklęć dodatnich; ujemne zawsze jak przy
    1 esencji. Kolejność losowań jest stała (4 liczby na zaklęcie), więc przy tym samym ziarnie liczba i rodzaje zaklęć
    nie zależą od liczby esencji - zmieniają się tylko wartości."""
    pool = I.pool_of(I.DEFS[def_id])
    if not pool:
        return []
    table = [(n, p) for n, p in B.ENCHANT_COUNT if not (at_least_one and n == 0)]
    tot = sum(p for _, p in table)
    x, acc, n = rng.random() * tot, 0.0, 1
    for k, p in table:
        acc += p
        if x < acc:
            n = k
            break
    out, used = [], set()
    power = B.ENCHANT_POWER[max(1, min(B.ENCHANT_ESSENCE_MAX, int(essences)))]
    for _ in range(min(n, B.ENCHANT_MAX)):
        choices = [e for e in pool if e not in used] or pool
        eid = rng.choice(sorted(choices))
        used.add(eid)
        stat, pos, neg = I.enchant_range(eid, q)
        xb, f0, xs = rng.random(), rng.random(), rng.random()
        positive = xs < B.ENCHANT_POSITIVE
        lo, hi = B.ENCHANT_BANDS[_band(xb, power if positive else B.ENCHANT_POWER[1]) - 1]
        f = lo + (hi - lo) * f0
        rngv = pos if positive else neg
        v = rngv[0] + (rngv[1] - rngv[0]) * f
        out.append({"e": eid, "v": round(v, 5)})
    return out


def roll_one_enchant(rng, def_id, q):
    """Dokładnie jedno zaklęcie (skrzynia, rozdz. 15.3): rodzaj z puli, znak dodatni 75%, moc jak przy 1 esencji.
    None, gdy przedmiot nie ma puli zaklęć."""
    pool = I.pool_of(I.DEFS[def_id])
    if not pool:
        return None
    eid = rng.choice(sorted(pool))
    _, pos, neg = I.enchant_range(eid, q)
    xb, f0, xs = rng.random(), rng.random(), rng.random()
    positive = xs < B.ENCHANT_POSITIVE
    lo, hi = B.ENCHANT_BANDS[_band(xb, B.ENCHANT_POWER[1]) - 1]
    rngv = pos if positive else neg
    return {"e": eid, "v": round(rngv[0] + (rngv[1] - rngv[0]) * (lo + (hi - lo) * f0), 5)}


# ------------------------------------------------------------------------------------------------
#  NAGRODY ZA ZDARZENIA
# ------------------------------------------------------------------------------------------------
def coins_for_xp(xp, rng):
    """Monety za wpis ćwiczenia (rozdz. 10.2): 0 poniżej 12 XP, inaczej max(1, round(floor(XP/12) x 0,8-1,2))."""
    if xp < B.COIN_XP_PER_COIN:
        return 0
    return max(1, int(round(math.floor(xp / B.COIN_XP_PER_COIN) * rng.uniform(*B.COIN_JITTER))))


def _egg(rng, q, src, since):
    goal = rng.choice(B.EGG_GOAL_TYPES)
    target = B.EGG_GOALS[q][B.EGG_GOAL_TYPES.index(goal)]
    return {"goal": goal, "target": target, "seed": rng.getrandbits(32), "since": since}


def _egg_contrib(h, kind, egg):
    """Wkład zdarzenia w cel wyklucia jajka (liczone tylko zdarzenia po zdobyciu jajka)."""
    g = egg["goal"]
    if kind == "dungeon":
        return 1.0 if g == "dungeons" else 0.0
    if kind != "exercise":
        return 0.0
    ex = C.EX_BY_ID.get(h.get("ex"))
    if ex is None:
        return 0.0
    sets = h.get("sets") or []
    if g == "reps":
        return float(sum(int(s.get("reps", 0) or 0) for s in sets)) if ex.mode == "R" else 0.0
    if g == "cardio":
        return sum((s.get("t", 0) or 0) / 60.0 for s in sets
                   if ex.mode in ("C", "D", "E") and (s.get("t", 0) or 0) >= B.EGG_CARDIO_MIN_SESSION)
    if g == "entries":
        return 1.0 if float(h.get("xp", 0) or 0) >= B.EGG_ENTRY_MIN_XP else 0.0
    return 0.0


def _mats(rng, src, n, table, max_q=6):
    """n jednostek surowców: każda z osobnym rzutem jakości; te same (surowiec, jakość) łączone w jedną partię.
    Od Bety 1.2 rodzaj surowca wg zapotrzebowania receptur (pick_material)."""
    agg = {}
    for _ in range(n):
        mid = pick_material(rng)
        q = min(max_q, pick_q(rng, table))
        agg[(mid, q)] = agg.get((mid, q), 0) + 1
    return [{"lot": "lt-" + R.h12(src, "m", k), "def": mid, "q": q, "n": c}
            for k, ((mid, q), c) in enumerate(sorted(agg.items()))]


def _quest_diff(data, h):
    qi = h.get("quest") or {}
    qs = (data.get("quests") or {}).get(qi.get("period"))
    if isinstance(qs, dict) and qs.get("start") == qi.get("start"):
        items = qs.get("items", [])
        i = qi.get("i")
        if isinstance(i, int) and 0 <= i < len(items):
            return int(items[i].get("diff", 1) or 1)
    return 1


def make_reward(data, rpg, h, kind, st):
    """Nagroda za jedno zdarzenie (deterministycznie z ziarna). Zwraca zdarzenie "reward" (jeszcze niedopisane)."""
    src = h["eid"]
    rng = random.Random(R.seed_for(rpg["uid"], src))
    day = h.get("date", "")
    ev = dict(t="reward", id="rw:" + src, src=src, stype=kind, at=R.now_iso(), day=day, ts=h.get("ts", ""),
              coins=0, mats=[], items=[], hatch=[], bal=B.BALANCE_VERSION)
    if kind == "exercise":
        ev["xp"] = float(h.get("xp", 0) or 0)
        ev["coins"] = coins_for_xp(ev["xp"], rng)
    elif kind == "quest":
        period = (h.get("quest") or {}).get("period") or "daily"
        diff = max(1, min(3, _quest_diff(data, h)))
        coins, (lo, hi), table = B.QUEST_REWARDS["weekly" if period == "weekly" else "daily"][diff]
        ev.update(coins=coins, period=period, diff=diff)
        ev["mats"] = _mats(rng, src, rng.randint(lo, hi), table, B.QUEST_MAX_QUALITY)
        rolled = any(e.get("stype") == "quest" and e.get("day") == day for e in st["rewards"].values())
        if not rolled:                                       # jeden rzut na jajko z zadań dziennie
            ev["eggRoll"] = True
            if rng.random() < B.QUEST_EGG_CHANCE:
                q = pick_q(rng, B.QUEST_EGG_QUALITY)
                ev["items"].append({"iid": "it-" + R.h12(src, "egg"), "def": "special_EGG", "q": q,
                                    "egg": _egg(rng, q, src, h.get("ts", ""))})
    elif kind == "dungeon":
        dg = C.DUNGEON_BY_ID.get(h.get("dungeon"))
        tier = dg["tier"] if dg else 0
        ev.update(tier=tier, dungeon=h.get("dungeon"))
        ev["coins"] = int(round(B.DUNGEON_COINS[tier] * rng.uniform(*B.DUNGEON_COIN_JITTER)))
        ev["mats"] = _mats(rng, src, rng.randint(*B.DG_MAT_COUNT[tier]), B.DG_MAT_QUALITY[tier])
        got_item = False
        if rng.random() < B.DG_EQUIP_CHANCE[tier]:
            did = pick_equipment(rng)
            q = pick_q(rng, B.DG_EQUIP_QUALITY[tier])
            ench = roll_enchants(rng, did, q, 1, True) if rng.random() < B.DG_ENCHANT_CHANCE[tier] else []
            ev["items"].append({"iid": "it-" + R.h12(src, "eq"), "def": did, "q": q, "lvl": 0, "ench": ench})
            got_item = True
        treasure = rng.random() < B.DG_TREASURE_CHANCE[tier]
        if treasure or (B.DG_GUARANTEE_ITEM and not got_item):
            tid = rng.choice(TREASURE_DEFS)
            ev["mats"].append({"lot": "lt-" + R.h12(src, "tr"), "def": tid, "q": pick_q(rng, B.DG_MAT_QUALITY[tier]), "n": 1})
        if rng.random() < B.DG_URANIT_CHANCE[tier]:
            ev["mats"].append({"lot": "lt-" + R.h12(src, "ur"), "def": "mat_URANIT", "q": B.URANIT_QUALITY,
                               "n": rng.randint(*B.DG_URANIT_COUNT)})
        if rng.random() < B.DG_ESSENCE_CHANCE[tier]:
            ev["mats"].append({"lot": "lt-" + R.h12(src, "es"), "def": "special_ESSENCE", "q": B.ESSENCE_QUALITY, "n": 1})
        first = not any(e.get("firstEgg") for e in st["rewards"].values())
        egg_roll = rng.random()
        quest_egg_today = any(e.get("stype") == "quest" and e.get("day") == day and
                              any(it.get("egg") for it in e.get("items", [])) for e in st["rewards"].values())
        if first:                                            # rozdz. 11.8: pierwszy dungeon od aktywacji
            ev["firstEgg"] = True
            ev["items"].append({"iid": "it-" + R.h12(src, "egg"), "def": "special_EGG", "q": 1,
                                "egg": _egg(rng, 1, src, h.get("ts", ""))})
        elif egg_roll < B.DG_EGG_CHANCE[tier] and not quest_egg_today:
            q = pick_q(rng, B.DG_EQUIP_QUALITY[tier])
            ev["items"].append({"iid": "it-" + R.h12(src, "egg"), "def": "special_EGG", "q": q,
                                "egg": _egg(rng, q, src, h.get("ts", ""))})
        gear = _gear_mat(rng, st, src, tier)                # v3.0 Beta 1.2: surowiec dla założonego wyposażenia
        if gear:
            ev["mats"].append(gear)
    # wkład w wyklucie posiadanych jajek (zdobytych wcześniej niż to zdarzenie)
    for it in st["items"].values():
        egg = it.get("egg")
        if not egg or it["state"] not in ("inventory", "equipped") or it.get("hatched"):
            continue
        if (egg.get("since") or "") >= (h.get("ts") or "") or it.get("src") == src:
            continue
        n = _egg_contrib(h, kind, egg)
        if n > 0:
            ev["hatch"].append({"egg": it["iid"], "n": round(n, 3)})
    # v3.0 Beta 1.4: XP peta (rozdz. 13.7, 31.1) - tylko dla peta aktywnego w chwili zdarzenia; dzienny limit 50 i limit
    # poziomu 30 nakłada dziennik (R._petxp), więc wynik jest ten sam także po połączeniu danych z dwóch telefonów
    pid = st.get("pet_active")
    if pid:
        n = P.xp_for(h, kind)
        if n > 0:
            ev["petxp"] = {"pet": pid, "n": n}
    return ev


def undo_sources(data, i):
    """Wpisy (eid), które znikną z historii po cofnięciu wpisu nr i - razem z kaskadą silnika (np. etap dungeonu
    cofa też ukończenie, a trening - nagrody za zadania, których warunek przestaje być spełniony). Liczone na kopii."""
    before = {h.get("eid") for h in data.get("history", []) if h.get("eid")}
    cp = {k: v for k, v in data.items() if k != "rpg"}
    eng = C.Engine(C.MemStore(__import__("copy").deepcopy(cp)))
    if eng.undo_entry(i, save=False) is None:
        return None
    after = {h.get("eid") for h in eng.s.data.get("history", []) if h.get("eid")}
    out = sorted(before - after)
    rpg = data.get("rpg")
    if isinstance(rpg, dict):                     # v3.0 Beta 1.3: dni z kryształami, które po cofnięciu przestałyby
        days = sorted(s for s in R.state(rpg)["rewards"] if s.startswith("day:"))     # się kwalifikować (rozdz. 31.3)
        if days:
            ok = set(crystal_days(eng.s.data, rpg.get("activatedAt")))
            out += [s for s in days if s[4:] not in ok]
    return out


def undo_check(data, i):
    """(True, None) albo (False, powód) - czy wpis nr i można cofnąć bez naruszania nagród RPG (rozdz. 16.3)."""
    if not isinstance(data.get("rpg"), dict):
        return True, None
    srcs = undo_sources(data, i)
    if srcs is None:
        return True, None
    return R.undo_lock(data["rpg"], srcs)


def _kind(h):
    if C.Engine.is_quest_bonus(h):
        return "quest"
    if C.Engine.is_dungeon_bonus(h):
        return "dungeon"
    if h.get("ex") in C.EX_BY_ID and h.get("sets"):
        return "exercise"
    return None


def crystal_days(data, act):
    """Dni z prawem do kryształów (rozdz. 15.1): dzień treningowy (min. REG_MIN_XP XP z samych ćwiczeń - ta sama
    definicja co w premii za regularność), od dnia aktywacji RPG, z co najmniej jednym wpisem ćwiczenia zapisanym po
    aktywacji (nowe zdarzenie, nie historia), i premia za regularność w tym dniu co najmniej x1.20.
    Premia liczona dokładnie jak w rdzeniu (regularity_state: dni treningowe z 60 dni przed dniem, train_chains) -
    tylko dni treningowe są wyliczone raz dla całej historii. XP ani premia za regularność się nie zmieniają."""
    hist = data.get("history", [])
    act = act or ""
    by = C.day_exercise_xp(hist)
    post = {h.get("date") for h in hist if h.get("ex") and (h.get("ts") or "") >= act}
    tdays = C.training_days(hist)
    out = []
    for d in sorted(by):
        if d < act[:10] or by[d] < C.REG_MIN_XP or d not in post:
            continue
        try:
            day = date.fromisoformat(d)
        except ValueError:
            continue
        lo = bisect.bisect_left(tdays, day - timedelta(days=60))
        hi = bisect.bisect_left(tdays, day)
        chains, alive, _ = C.train_chains(tdays[lo:hi], day - timedelta(days=1))
        n = chains[-1][2] if alive else 0
        if 1.0 + min(C.REG_MAX, C.REG_STEP * n) >= B.CRYSTAL_MIN_MULT - 1e-9:
            out.append(d)
    return out


def regularity_mult(hist, d):
    return C.regularity_state(hist, date.fromisoformat(d))["mult"]


def make_crystal_reward(data, rpg, d, gen=1, now=None):
    """Nagroda 5 kryształów za dzień d (rozdz. 31.3): data, wpisy dnia, wynik sprawdzenia regularności, kwota, partia."""
    hist = data.get("history", [])
    day_entries = [h for h in hist if h.get("ex") and h.get("date") == d and h.get("eid")]
    rid = "rw:day:" + d + ("" if gen <= 1 else f":{gen}")
    return dict(t="reward", id=rid, src="day:" + d, stype="regularity", at=now or R.now_iso(), day=d,
                ts=max((h.get("ts") or "" for h in day_entries), default=""), coins=0, crystals=B.CRYSTALS_PER_DAY,
                mats=[], items=[], hatch=[], bal=B.BALANCE_VERSION, entries=[h["eid"] for h in day_entries],
                xp=round(sum(float(h.get("xp", 0) or 0) for h in day_entries), 1), mult=round(regularity_mult(hist, d), 2))


def sync_rewards(data, now=None):
    """Nagrody RPG za nowe zdarzenia i cofnięcie nagród wpisów, których już nie ma. Zwraca listę nowych nagród.
    v3.0 Beta 1.3: także kryształy za dni treningowe przy regularności x1.20 (i ich cofnięcie, gdy dzień przestał się
    kwalifikować, a kryształy nie zostały wydane - rozdz. 31.3)."""
    rpg = R.ensure(data, now)
    act = rpg.get("activatedAt") or ""
    hist = data.get("history", [])
    eids = {h.get("eid") for h in hist if h.get("eid")}
    cdays = crystal_days(data, act)
    R.reverse_missing(rpg, eids | {"day:" + d for d in cdays}, now)
    st = R.state(rpg)
    known = set(st["rewards"]) | {e["src"] for e in rpg["events"] if e.get("t") == "reward"}
    new = []
    for h in sorted((h for h in hist if h.get("eid") and (h.get("ts") or "") >= act and h["eid"] not in known),
                    key=lambda h: (h.get("ts", ""), h["eid"])):
        k = _kind(h)
        if k is None:
            continue
        ev = make_reward(data, rpg, h, k, st)
        if R.add_event(rpg, ev):
            new.append(ev)
            st = R.state(rpg)
    for d in cdays:                                     # kryształy (po nagrodach za wpisy tego dnia)
        if "day:" + d in st["rewards"]:
            continue
        gen = 1 + sum(1 for e in rpg["events"] if e.get("t") == "reward" and e.get("src") == "day:" + d)
        ev = make_crystal_reward(data, rpg, d, gen, now)
        if R.add_event(rpg, ev):
            new.append(ev)
            st = R.state(rpg)
    return new


# ------------------------------------------------------------------------------------------------
#  OPIS NAGRÓD (okno nagrody, szczegóły wpisu)
# ------------------------------------------------------------------------------------------------
def q_label(q):
    return B.QUALITY_NAMES[int(q)]


def plural(n, one, few, many):
    """Odmiana po polsku: 1 moneta, 2-4 monety (oprócz 12-14), 5+ monet."""
    n = abs(int(n))
    if n == 1:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def monet(n):
    return f"{n} {plural(n, 'moneta', 'monety', 'monet')}"


def krysztalow(n):
    return f"{n} {plural(n, 'kryształ', 'kryształy', 'kryształów')}"


def egg_goal_text(goal, target):
    one, few, many, extra = B.EGG_GOAL_NAMES[goal]
    return f"{target} {plural(target, one, few, many)}{extra}"


def merge_events(evs):
    """Kilka nagród naraz (np. dungeon + zadanie) jako jedna - do okna nagrody: monety razem, surowce zsumowane."""
    out, mats = {"coins": 0, "crystals": 0, "items": [], "mats": []}, {}
    for e in evs:
        out["coins"] += int(e.get("coins", 0) or 0)
        out["crystals"] += int(e.get("crystals", 0) or 0)
        out["items"] += e.get("items", [])
        for m in e.get("mats", []):
            k = (m["def"], m["q"], bool(m.get("gear")))
            if k in mats:
                mats[k]["n"] += m["n"]
            else:
                mats[k] = dict(m)
                out["mats"].append(mats[k])
    return out


def reward_lines(ev):
    """Linie nagrody RPG: [tekst, kolor]."""
    out = []
    if ev.get("coins"):
        out.append([f"+{monet(ev['coins'])}", "#f2c230"])
    if ev.get("crystals"):                               # v3.0 Beta 1.3
        out.append([f"+{krysztalow(ev['crystals'])} za regularny trening (premia ×1.20)", "#5ccfee"])
    for it in ev.get("items", []):
        d = I.DEFS[it["def"]]
        if it.get("egg"):
            eg = it["egg"]
            out.append([f"Jajko peta ({q_label(it['q'])}) - cel wyklucia: {egg_goal_text(eg['goal'], eg['target'])}",
                        B.QUALITY_COLOR[it["q"]]])
        else:
            extra = f", zaklęcia: {len(it['ench'])}" if it.get("ench") else ""
            out.append([f"Łup: {d['name']} ({q_label(it['q'])}{extra})", B.QUALITY_COLOR[it["q"]]])
    for m in ev.get("mats", []):
        if m.get("gear"):
            out.append([f"Dla Twojego wyposażenia: {I.DEFS[m['def']]['name']} ×{m['n']} ({q_label(m['q'])})",
                        B.QUALITY_COLOR[int(m["q"])]])
    mats = [m for m in ev.get("mats", []) if I.DEFS[m["def"]]["category"] == "material" and not m.get("gear")]
    others = [m for m in ev.get("mats", []) if I.DEFS[m["def"]]["category"] != "material"]
    for m in others:
        d = I.DEFS[m["def"]]
        nm = "Skarb" if d["category"] == "treasure" else "Przedmiot"
        out.append([f"{nm}: {d['name']} ({q_label(m['q'])})" + (f" ×{m['n']}" if m["n"] > 1 else ""), B.QUALITY_COLOR[m["q"]]])
    if mats:
        parts = [f"{I.DEFS[m['def']]['name']}" + (f" ×{m['n']}" if m["n"] > 1 else "") + f" ({q_label(m['q'])})"
                 for m in mats if m["def"] != "mat_URANIT"]
        if parts:
            out.append(["Surowce: " + ", ".join(parts), "#c9d1dc"])
        for m in mats:
            if m["def"] == "mat_URANIT":
                out.append([f"Uranit ×{m['n']} (Rzadki)", B.QUALITY_COLOR[3]])
    return out


# ------------------------------------------------------------------------------------------------
#  HANDLARZ (rozdz. 10.6, 10.7)
# ------------------------------------------------------------------------------------------------
def round5(x):
    return int(max(5, 5 * round(x / 5.0)))


def merchant_date(rpg, today=None):
    """Data ofert: dzisiejsza, ale nigdy wcześniejsza niż zapisana (cofnięcie zegara nie przywraca starych ofert)."""
    t = (today or date.today()).isoformat()
    last = (rpg.get("merchant") or {}).get("lastDate", "")
    d = max(t, last)
    if d != last:
        rpg.setdefault("merchant", {})["lastDate"] = d
        R.touch(rpg)
    return d


def _merchant_q(rng):
    if rng.random() < B.MERCHANT_Q4_CHANCE:
        return 4
    return pick_q(rng, B.MERCHANT_QUALITY)


def offers(rpg, today=None):
    """8 ofert dnia (deterministyczne z profilu RPG, daty i wersji handlarza). Kupione oferty oznaczone."""
    d = merchant_date(rpg, today)
    rng = random.Random(R.seed_for(rpg["uid"], f"handlarz:{d}:{B.MERCHANT_VERSION}"))
    bought = {e.get("offer") for e in rpg.get("events", []) if e.get("t") == "buy"}
    out = []
    basics = ["mat_" + m for m in K.BASIC_MATS]
    non_basic = [m for m in STANDARD_MATS if m not in basics]
    for k, kind in enumerate(B.MERCHANT_SLOTS):
        oid = f"{d}:{k}"
        if kind in ("basic_mat", "other_mat"):
            did = rng.choice(basics if kind == "basic_mat" else non_basic)
            q, n = _merchant_q(rng), rng.randint(*B.MERCHANT_MAT_COUNT)
            unit = I.sell_value(did, q)
            price = round5(unit * n * rng.uniform(*B.MERCHANT_PRICE_MULT))
        elif kind == "equip":
            did, q, n = pick_equipment(rng), _merchant_q(rng), 1
            price = round5(I.sell_value(did, q, 0) * rng.uniform(*B.MERCHANT_PRICE_MULT))
        elif kind == "treasure":
            did, q, n = rng.choice(TREASURE_DEFS), _merchant_q(rng), 1
            price = round5(I.sell_value(did, q) * rng.uniform(*B.MERCHANT_PRICE_MULT))
        else:                                               # oferta specjalna
            x = rng.random()
            if x < B.MERCHANT_ESSENCE_CHANCE:
                did, q, n = "special_ESSENCE", B.ESSENCE_QUALITY, 1
            elif x < 0.70:
                did, q, n = "mat_URANIT", B.URANIT_QUALITY, rng.randint(1, 2)
            else:
                did = rng.choice([m for m in non_basic if I.DEFS[m]["group"] in ("alchemy", "gem")])
                q, n = min(3, _merchant_q(rng) + 1), rng.randint(1, 3)
            price = round5(I.sell_value(did, q) * n * rng.uniform(*B.MERCHANT_PRICE_MULT))
        out.append(dict(id=oid, kind=kind, def_id=did, q=q, n=n, price=price, bought=oid in bought))
    return d, out


def buy(rpg, offer_id, today=None, now=None):
    d, offs = offers(rpg, today)
    o = next((x for x in offs if x["id"] == offer_id), None)
    if o is None:
        return False, "Ta oferta już wygasła - handlarz ma nowe towary."
    if o["bought"]:
        return False, "Ten towar został już kupiony."
    st = R.state(rpg)
    if st["coins"] < o["price"]:
        return False, f"Brakuje monet: masz {st['coins']}, potrzeba {o['price']}."
    dd = I.DEFS[o["def_id"]]
    if dd.get("stack"):
        out = {"lot": "lt-" + R.h12("buy", rpg["uid"], offer_id), "def": o["def_id"], "q": o["q"], "n": o["n"]}
    else:
        out = {"iid": "it-" + R.h12("buy", rpg["uid"], offer_id), "def": o["def_id"], "q": o["q"]}
    ok = R.add_event(rpg, dict(t="buy", id="by:" + offer_id, offer=offer_id, at=now or R.now_iso(), price=o["price"],
                                out=out))
    return (True, o) if ok else (False, "Ten towar został już kupiony.")


def item_sell_value(it):
    return I.sell_value(it["def"], it["q"], it.get("lvl", 0), len(it.get("ench", [])))


def sell_item(rpg, iid, now=None):
    st = R.state(rpg)
    it = st["items"].get(iid)
    if not it or it["state"] not in ("inventory", "equipped"):
        return False, "Nie masz tego przedmiotu."
    if it["state"] == "equipped":
        return False, "Najpierw zdejmij przedmiot (Zdejmij i sprzedaj)."
    if I.DEFS[it["def"]].get("nosell"):
        return False, "Skrzyni nie można sprzedać - otwórz ją (Handlarz → Skrzynie albo karta skrzyni)."
    v = item_sell_value(it)
    R.add_event(rpg, dict(t="sale", id="sl:" + secrets.token_hex(6), at=now or R.now_iso(), iid=iid, coins=v))
    return True, v


def sell_stack(rpg, def_id, q, n, now=None):
    st = R.state(rpg)
    have = R.stacks(st).get((def_id, int(q)), 0)
    n = int(n)
    if n <= 0 or n > have:
        return False, f"Masz tylko {have} szt."
    v = I.sell_value(def_id, q) * n
    R.add_event(rpg, dict(t="sale", id="sl:" + secrets.token_hex(6), at=now or R.now_iso(),
                          stack={"def": def_id, "q": int(q), "n": n}, coins=v))
    return True, v
