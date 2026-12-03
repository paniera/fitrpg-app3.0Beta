# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - TRYB DEVELOPERSKI (v3.0 Beta 1.3, prośba użytkownika 03.12.2026). Tylko do testów w becie.

Dwie czynności, każda jako jedno zdarzenie "dev" w dzienniku RPG (fitrpg_rpg_storage):
  - dodanie dowolnego przedmiotu w wybranej ilości i jakości (wyposażenie także z poziomem i losowymi zaklęciami,
    surowce, skarby, esencje, Uranit, zwoje, jajka, skrzynie) albo monet / kryształów,
  - symulacja przejścia dowolnej liczby dungeonów wybranego poziomu jednym dotknięciem: łup liczony TYM SAMYM
    generatorem co prawdziwe dungeony (fitrpg_rpg_economy.make_reward, aktualny balans, także surowce dla założonego
    wyposażenia), ale bez wpisów w historii treningów.
Zdarzenia "dev" nie są związane z historią: nie dają XP, nie zmieniają poziomu, rekordów, odznak, zadań ani
regularności, nie cofają się przy cofaniu wpisów i ich nie blokują. Przedmioty mają pochodzenie „tryb developerski”.
"""
import random
import secrets
from datetime import date

import fitrpg_core as C
import fitrpg_rpg_balans as B
import fitrpg_rpg_economy as E
import fitrpg_rpg_items as I
import fitrpg_rpg_storage as R

COINS, CRYSTALS = "dev_COINS", "dev_CRYSTALS"            # pseudo-definicje na liście „Dodaj przedmiot”
PETXP = "dev_PETXP"                                      # v3.0 Beta 1.4: XP aktywnego peta (bez limitu dziennego)


def catalog():
    """Lista do wyboru: monety, kryształy, XP peta i wszystkie definicje gry (id, nazwa, kategoria, jakości, stos /
    sztuki)."""
    out = [dict(id=COINS, name="Monety", cat="currency", qs=[], stack=True, equip=False),
           dict(id=CRYSTALS, name="Kryształy", cat="currency", qs=[], stack=True, equip=False),
           dict(id=PETXP, name="XP aktywnego peta", cat="currency", qs=[], stack=True, equip=False)]
    for d in I.DEFS.values():
        out.append(dict(id=d["id"], name=d["name"], cat=d["category"], qs=list(d["qualities"]), stack=bool(d.get("stack")),
                        equip=I.is_equipment(d), sub=d.get("slot") or d.get("group") or ""))
    return out


def _clamp(v, lo, hi):
    return max(lo, min(hi, int(v)))


def _scroll(rng, q):
    """Zwój z losowym zaklęciem (jak po wyciągnięciu z losowego wyposażenia tej jakości)."""
    did = E.pick_equipment(rng)
    one = E.roll_one_enchant(rng, did, q) or {"e": "E01", "v": I.enchant_range("E01", q)[1][1]}
    return dict(e=one["e"], v=one["v"], srcDef=did, srcQ=q)


def grant(rpg, def_id, q=1, n=1, lvl=0, enchants="none", token=None, now=None, ready=False):
    """Dodanie przedmiotu / surowca / waluty. enchants: "none" albo "random" (wyposażenie: 1-3 losowe zaklęcia jak
    w zaklętym łupie). ready (jajka, Beta 1.4): jajko od razu gotowe do wyklucia. XP peta trafia do aktywnego peta
    (bez limitu dziennego, nic ponad poziom 30). Zwraca (True, zdarzenie) albo (False, powód)."""
    tok = str(token or secrets.token_hex(8))
    at = now or R.now_iso()
    ev = dict(t="dev", kind="grant", id="dv:" + tok, at=at, def_id=def_id, coins=0, crystals=0, mats=[], items=[],
              hatch=[])
    if def_id == COINS:
        ev["coins"] = _clamp(n, 1, B.DEV_MAX_COINS)
    elif def_id == CRYSTALS:
        ev["crystals"] = _clamp(n, 1, B.DEV_MAX_COINS)
    elif def_id == PETXP:
        pid = R.state(rpg)["pet_active"]
        if not pid:
            return False, "Najpierw ustaw aktywnego peta (RPG → Pety)."
        ev["petxp"] = {"pet": pid, "n": _clamp(n, 1, B.DEV_MAX_COUNT)}
    else:
        d = I.DEFS.get(def_id)
        if not d:
            return False, "Nie ma takiego przedmiotu."
        q = int(q)
        if q not in d["qualities"]:
            q = d["qualities"][0]
        n = _clamp(n, 1, B.DEV_MAX_COUNT)
        ev["q"], ev["count"] = q, n          # "count", nie "n": pole "n" to numer kolejny zdarzenia (add_event)
        if d.get("stack"):
            ev["mats"].append({"lot": "lt-" + R.h12("dev", rpg.get("uid", ""), tok), "def": def_id, "q": q, "n": n})
        else:
            rng = random.Random(R.seed_for(rpg.get("uid", ""), "dev:" + tok))
            lvl = _clamp(lvl, 0, B.LEVEL_MAX) if I.is_equipment(d) else 0
            for k in range(n):
                it = {"iid": "it-" + R.h12("dev", rpg.get("uid", ""), tok, k), "def": def_id, "q": q, "lvl": lvl, "ench": []}
                if I.is_equipment(d) and enchants == "random":
                    it["ench"] = E.roll_enchants(rng, def_id, q, 1, True)
                elif def_id == "special_SCROLL":
                    it["scroll"] = _scroll(rng, q)
                elif def_id == "special_EGG":
                    it["egg"] = E._egg(rng, q, ev["id"], at)
                    if ready:                    # cel wyklucia od razu osiągnięty (wkład tego zdarzenia)
                        ev["hatch"].append({"egg": it["iid"], "n": it["egg"]["target"]})
                elif def_id == R.CHEST:
                    it["seed"] = rng.getrandbits(62)
                ev["items"].append(it)
            ev["lvl"], ev["enchants"] = lvl, enchants
            if def_id == "special_EGG":
                ev["ready"] = bool(ready)
    if not R.add_event(rpg, ev):
        return False, "To dodanie zostało już wykonane."
    return True, ev


def _tier_dungeon(tier):
    return next(d for d in C.DUNGEONS if d["tier"] == tier)


def simulate(data, rpg, tier, n, token=None, now=None):
    """Symulacja n ukończonych dungeonów poziomu tier (0 Brąz ... 5 Elita): łup każdego dungeonu z make_reward (ziarno
    z identyfikatora symulacji), surowce zsumowane w partie, wyposażenie i jajka jako osobne egzemplarze. Surowiec
    „dla Twojego wyposażenia” uwzględnia łup poprzednich dungeonów tej samej symulacji. Gwarantowane pierwsze jajko
    i postęp wyklucia jajek nie są symulowane. Zwraca (True, zdarzenie) albo (False, powód)."""
    tier = _clamp(tier, 0, len(C.TIER_NAMES) - 1)
    n = _clamp(n, 1, B.DEV_MAX_DUNGEONS)
    tok = str(token or secrets.token_hex(8))
    at = now or R.now_iso()
    st = R.state(rpg)
    eq_items = {iid: st["items"][iid] for iid in st["equipment"].values() if iid in st["items"]}
    sim = dict(items=eq_items, equipment=st["equipment"], rewards={"_": {"firstEgg": True}}, have=dict(R.stacks(st)))
    dg = _tier_dungeon(tier)
    coins, agg, items, gear_n, counts = 0, {}, [], 0, {}
    day = date.today().isoformat()
    for k in range(n):
        h = dict(eid=f"dev:{tok}:{k}", date=day, ts=at, dungeon=dg["id"])
        ev = E.make_reward(data, rpg, h, "dungeon", sim)
        coins += int(ev["coins"])
        for m in ev["mats"]:
            key = (m["def"], int(m["q"]))
            agg[key] = agg.get(key, 0) + int(m["n"])
            sim["have"][key] = sim["have"].get(key, 0) + int(m["n"])
            if m.get("gear"):
                gear_n += int(m["n"])
        for it in ev["items"]:
            items.append(it)
            ck = "egg" if it.get("egg") else "eq"
            counts[ck] = counts.get(ck, 0) + 1
    mats = [{"lot": "lt-" + R.h12("dev", rpg.get("uid", ""), tok, k), "def": d_, "q": q, "n": c}
            for k, ((d_, q), c) in enumerate(sorted(agg.items()))]
    ev = dict(t="dev", kind="sim", id="dv:" + tok, at=at, tier=tier, count=n, dungeon=dg["id"], coins=coins, crystals=0,
              mats=mats, items=items, gear=gear_n)
    if not R.add_event(rpg, ev):
        return False, "Ta symulacja została już wykonana."
    return True, ev


def summary(ev):
    """Podsumowanie zdarzenia dev do okna wyniku: monety, esencje, Uranit, skarby, surowce wg jakości, wyposażenie wg
    jakości (z liczbą zaklętych), jajka."""
    by_q_mat, by_q_eq, ench, eggs = {}, {}, 0, 0
    ess = ur = tre = 0
    for m in ev.get("mats", []):
        d = I.DEFS[m["def"]]
        if m["def"] == "special_ESSENCE":
            ess += m["n"]
        elif m["def"] == "mat_URANIT":
            ur += m["n"]
        elif d["category"] == "treasure":
            tre += m["n"]
        else:
            by_q_mat[int(m["q"])] = by_q_mat.get(int(m["q"]), 0) + int(m["n"])
    for it in ev.get("items", []):
        if it.get("egg"):
            eggs += 1
        elif I.is_equipment(I.DEFS[it["def"]]):
            by_q_eq[int(it["q"])] = by_q_eq.get(int(it["q"]), 0) + 1
            ench += 1 if it.get("ench") else 0
    return dict(coins=int(ev.get("coins", 0)), crystals=int(ev.get("crystals", 0)), essences=ess, uranit=ur,
                treasures=tre, mats=sum(by_q_mat.values()), mats_q=by_q_mat, equip=sum(by_q_eq.values()),
                equip_q=by_q_eq, enchanted=ench, eggs=eggs, gear=int(ev.get("gear", 0)),
                items=len(ev.get("items", [])))
