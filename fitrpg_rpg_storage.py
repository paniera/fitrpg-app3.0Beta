# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - STAN RPG PROFILU: dziennik zdarzeń, partie (loty), pochodzenie nagród, cofanie, łączenie danych.

Dane RPG są w osobnym obiekcie data["rpg"] - dotychczasowe pola profilu (historia, XP, rekordy...) się nie zmieniają.
Źródłem prawdy jest DZIENNIK ZDARZEŃ (rpg["events"], specyfikacja v3.0 rozdz. 16 i 22):
  reward   - nagroda za zdarzenie treningowe (wpis ćwiczenia, ukończenie dungeonu, zadanie): monety, partie surowców,
             egzemplarze przedmiotów, wkład w wyklucie jajek; id = "rw:" + eid wpisu (idempotencja),
  reverse  - cofnięcie nagrody (wpis cofnięty w historii, nagrody nietknięte),
  sale     - sprzedaż u handlarza (egzemplarz albo część stosu) -> nowa partia monet,
  buy      - zakup u handlarza (monety z partii FIFO) -> egzemplarz albo partia surowca.
Stan (ekwipunek, saldo, partie, odkrycia kolekcji, blokady cofania) jest wyliczany z dziennika - zawsze tak samo, także
po połączeniu danych z dwóch telefonów (suma zdarzeń po id). Wyposażenie postaci i wygląd to małe stany z czasem zmiany
(nowsza zmiana wygrywa przy łączeniu).

Moduł nie zmienia XP ani żadnych obliczeń silnika treningowego (fitrpg_core).
"""
import copy
import hashlib
import secrets
from datetime import datetime

import fitrpg_rpg_balans as B
import fitrpg_rpg_items as I


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def h12(*parts):
    return hashlib.sha1("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def seed_for(uid, src):
    """Ziarno losowania nagrody (rozdz. 22.9): profil RPG + zdarzenie źródłowe + wersja systemu nagród."""
    return int(hashlib.sha256(f"{uid}|{src}|{B.REWARD_SYSTEM_VERSION}".encode("utf-8")).hexdigest()[:16], 16)


# ------------------------------------------------------------------------------------------------
#  STRUKTURA
# ------------------------------------------------------------------------------------------------
def new_rpg(now=None):
    return dict(schema=B.SCHEMA_VERSION, uid=secrets.token_hex(6), activatedAt=now or now_iso(), balance=B.BALANCE_VERSION,
                events=[], equipment={}, cosmetics=dict(B.COSMETIC_DEFAULT, at=""), flags={}, merchant={"lastDate": ""},
                conflicts=[])


def ensure(data, now=None):
    """data["rpg"] - tworzony przy pierwszym otwarciu profilu w v3.0 (aktywacja). Stare dane nie dostają nagród
    wstecz: nagradzane są tylko zdarzenia od chwili aktywacji (rozdz. 0 pkt 5-6, 22.11)."""
    r = data.get("rpg")
    if not isinstance(r, dict) or not r.get("uid"):
        data["rpg"] = r = new_rpg(now)
    for k, v in (("events", []), ("equipment", {}), ("cosmetics", dict(B.COSMETIC_DEFAULT, at="")), ("flags", {}),
                 ("merchant", {"lastDate": ""}), ("conflicts", [])):
        r.setdefault(k, copy.deepcopy(v))
    return r


# ------------------------------------------------------------------------------------------------
#  STAN WYLICZANY Z DZIENNIKA
# ------------------------------------------------------------------------------------------------
_CACHE = {}
_REV = {}                    # licznik zmian stanu poza danymi (nie trafia do zapisu - nie zmienia skrótu danych)


def _ev_key(e):
    """Kolejność przyczynowa: czas zdarzenia (nigdy nie cofa się na jednym urządzeniu - add_event) i numer kolejny."""
    return (e.get("at", ""), int(e.get("n", 0) or 0))


def state(rpg):
    """Stan z dziennika: egzemplarze, partie, saldo, odkrycia, blokady. Wynik zapamiętany do kolejnej zmiany."""
    ev = rpg.get("events", [])
    key = (id(rpg), len(ev), ev[-1]["id"] if ev else "", _REV.get(id(rpg), 0))
    c = _CACHE.get(id(rpg))
    if c and c[0] == key:
        return c[1]
    st = _rebuild(rpg)
    _CACHE.clear()
    _CACHE[id(rpg)] = (key, st)
    return st


def touch(rpg):
    _REV[id(rpg)] = _REV.get(id(rpg), 0) + 1


def _rebuild(rpg):
    items, lots, rewards, reversed_, discovered = {}, {}, {}, set(), set()
    debt, sales, buys, hatch = 0, [], [], {}
    events = sorted(rpg.get("events", []), key=_ev_key)
    for e in events:
        if e.get("t") == "reverse":
            reversed_.add(e.get("ref"))
    for o, e in enumerate(events):
        t = e.get("t")
        if t == "reward":
            if e["id"] in reversed_:
                continue
            rewards[e["src"]] = e
            if e.get("coins"):
                lots["cn-" + e["id"]] = dict(id="cn-" + e["id"], kind="coin", amt=int(e["coins"]), rem=int(e["coins"]),
                                             src=e["src"], at=e["at"], ord=o, used=[])
            for m in e.get("mats", []):
                lots[m["lot"]] = dict(id=m["lot"], kind="stack", def_=m["def"], q=int(m["q"]), amt=int(m["n"]),
                                      rem=int(m["n"]), src=e["src"], at=e["at"], ord=o, used=[])
                discovered.add((m["def"], int(m["q"])))
            for it in e.get("items", []):
                items[it["iid"]] = dict(it, src=e["src"], at=e["at"], state="inventory", lvl=it.get("lvl", 0),
                                        ench=list(it.get("ench", [])), hist=[])
                discovered.add((it["def"], int(it["q"])))
            for hc in e.get("hatch", []):
                hatch.setdefault(hc["egg"], []).append((e["src"], float(hc["n"])))
        elif t == "sale":
            ok = False
            if e.get("iid"):
                it = items.get(e["iid"])
                if it and it["state"] in ("inventory", "equipped"):
                    it["state"], it["soldAt"] = "sold", e["at"]
                    ok = True
            elif e.get("stack"):
                ok = _consume(lots, "stack", e["stack"]["n"], e["id"], def_=e["stack"]["def"], q=int(e["stack"]["q"])) == 0
            if ok and e.get("coins"):
                lots["cn-" + e["id"]] = dict(id="cn-" + e["id"], kind="coin", amt=int(e["coins"]), rem=int(e["coins"]),
                                             src=e["id"], at=e["at"], ord=o, used=[])
            sales.append(dict(e, ok=ok))
        elif t == "buy":
            short = _consume(lots, "coin", int(e["price"]), e["id"])
            debt += short
            out = e.get("out", {})
            if out.get("iid"):
                items[out["iid"]] = dict(iid=out["iid"], **{"def": out["def"]}, q=int(out["q"]), lvl=0, ench=[],
                                         src=e["id"], at=e["at"], state="inventory", hist=[])
                discovered.add((out["def"], int(out["q"])))
            elif out.get("lot"):
                lots[out["lot"]] = dict(id=out["lot"], kind="stack", def_=out["def"], q=int(out["q"]), amt=int(out["n"]),
                                        rem=int(out["n"]), src=e["id"], at=e["at"], ord=o, used=[])
                discovered.add((out["def"], int(out["q"])))
            buys.append(e)
    coins = sum(l["rem"] for l in lots.values() if l["kind"] == "coin") - debt
    # jajka: postęp wyklucia z wkładów zdarzeń (tylko nagrody niecofnięte)
    for it in items.values():
        if it.get("egg"):
            got = hatch.get(it["iid"], [])
            it["eggProgress"] = min(float(it["egg"]["target"]), sum(n for _, n in got))
            it["eggSources"] = [s for s, _ in got]
    eq = {}
    for slot, v in (rpg.get("equipment") or {}).items():
        iid = (v or {}).get("iid")
        it = items.get(iid)
        if it and it["state"] == "inventory":
            it["state"] = "equipped"
            eq[slot] = iid
    return dict(items=items, lots=lots, rewards=rewards, reversed=reversed_, discovered=discovered, coins=coins,
                debt=debt, sales=sales, buys=buys, equipment=eq)


def _consume(lots, kind, n, by, def_=None, q=None):
    """Zużycie FIFO z partii (monety albo stos danego surowca / skarbu). Zwraca niedobór (0 = wystarczyło)."""
    need = int(n)
    for l in sorted((l for l in lots.values() if l["kind"] == kind and l["rem"] > 0 and
                     (def_ is None or (l["def_"] == def_ and l["q"] == q))), key=lambda l: (l["ord"], l["id"])):
        take = min(need, l["rem"])
        l["rem"] -= take
        l["used"].append(by)
        need -= take
        if need <= 0:
            break
    return max(0, need)


def add_event(rpg, ev):
    """Dopisuje zdarzenie (idempotentnie po id) z numerem kolejnym i czasem, który nigdy nie jest wcześniejszy od
    poprzedniego zdarzenia (cofnięcie zegara nie zmienia kolejności zakupów i nagród). Zwraca True, gdy dopisano."""
    if any(e.get("id") == ev["id"] for e in rpg["events"]):
        return False
    last = max((e.get("at", "") for e in rpg["events"]), default="")
    if ev.get("at", "") < last:
        ev["at"] = last
    rpg["seq"] = int(rpg.get("seq", 0) or 0) + 1
    ev["n"] = rpg["seq"]
    rpg["events"].append(ev)
    touch(rpg)
    return True


# ------------------------------------------------------------------------------------------------
#  EKWIPUNEK: widoki, stosy, wyposażenie
# ------------------------------------------------------------------------------------------------
def stacks(st):
    """Stosy widoczne w ekwipunku: suma partii o tej samej definicji i jakości."""
    agg = {}
    for l in st["lots"].values():
        if l["kind"] == "stack" and l["rem"] > 0:
            k = (l["def_"], l["q"])
            agg[k] = agg.get(k, 0) + l["rem"]
    return agg


def owned_items(st):
    return {k: v for k, v in st["items"].items() if v["state"] in ("inventory", "equipped")}


def equipped_map(rpg):
    """{slot: egzemplarz} do statystyk postaci."""
    st = state(rpg)
    return {slot: st["items"][iid] for slot, iid in st["equipment"].items() if iid in st["items"]}


def _set_slot(rpg, slot, iid, at):
    rpg.setdefault("equipment", {})[slot] = {"iid": iid, "at": at}
    touch(rpg)


def equip(rpg, iid, slot=None, now=None):
    """Zakłada egzemplarz. Zasady (rozdz. 2.3): broń dwuręczna zajmuje obie ręce (lewa = blokada), tarcza / katalizator /
    druga broń tylko przy broni jednoręcznej, dwa pierścienie - różne egzemplarze, jeden egzemplarz w jednym slocie."""
    st = state(rpg)
    it = st["items"].get(iid)
    if not it or it["state"] not in ("inventory", "equipped"):
        return False, "Nie masz tego przedmiotu."
    d = I.DEFS[it["def"]]
    allowed = I.slots_for(d)
    if not allowed:
        return False, "Tego przedmiotu nie można założyć."
    at = now or now_iso()
    eq = dict(st["equipment"])
    if slot is None:
        slot = next((s for s in allowed if s not in eq), allowed[0])
        if d.get("slot") == "weapon":
            slot = "mainHand" if "mainHand" not in eq or d["hands"] == 2 else ("offHand" if "offHand" not in eq else "mainHand")
    if slot not in allowed:
        return False, "Ten przedmiot nie pasuje do tego miejsca."
    main = st["items"].get(eq.get("mainHand"))
    if slot == "offHand":
        if main and main["iid"] != iid and I.DEFS[main["def"]].get("hands") == 2:
            return False, "Lewa ręka jest zajęta przez broń dwuręczną. Najpierw zdejmij broń dwuręczną."
    for s, v in list(eq.items()):                       # ten sam egzemplarz nie może być w dwóch miejscach
        if v == iid and s != slot:
            _set_slot(rpg, s, None, at)
    if d.get("slot") == "weapon" and d["hands"] == 2 and slot == "mainHand" and eq.get("offHand"):
        _set_slot(rpg, "offHand", None, at)             # dwuręczna zwalnia lewą rękę
    _set_slot(rpg, slot, iid, at)
    return True, slot


def unequip(rpg, slot, now=None):
    _set_slot(rpg, slot, None, now or now_iso())
    return True


def two_handed_lock(rpg):
    """Czy lewa ręka jest zablokowana bronią dwuręczną (do wyświetlenia symbolu blokady)."""
    eq = equipped_map(rpg)
    m = eq.get("mainHand")
    return bool(m and I.DEFS[m["def"]].get("hands") == 2)


# ------------------------------------------------------------------------------------------------
#  COFANIE WPISÓW A NAGRODY (rozdz. 16)
# ------------------------------------------------------------------------------------------------
def reward_lock(st, src):
    """Powód, dla którego nagrody z wpisu `src` nie są już nienaruszone (None = można cofnąć)."""
    e = st["rewards"].get(src)
    if not e:
        return None
    lot = st["lots"].get("cn-" + e["id"])
    if lot and lot["rem"] < lot["amt"]:
        return "monety z tej nagrody zostały wydane"
    for m in e.get("mats", []):
        l = st["lots"].get(m["lot"])
        if l and l["rem"] < l["amt"]:
            return "surowiec z tej nagrody został sprzedany" if any(u.startswith("sl:") for u in l["used"]) \
                else "surowiec z tej nagrody został zużyty"
    for it in e.get("items", []):
        cur = st["items"].get(it["iid"])
        if not cur:
            continue
        if cur["state"] == "sold":
            return "przedmiot z tej nagrody został sprzedany"
        if cur["state"] == "consumed":
            return "przedmiot z tej nagrody został zużyty"
        if cur.get("hist"):
            return "przedmiot z tej nagrody został ulepszony albo zaklęty"
        if cur.get("egg") and cur.get("hatched"):
            return "jajko z tej nagrody zostało już wyklute"
    return None


def undo_lock(rpg, srcs):
    """Czy cofnięcie wpisów `srcs` (eid wpisów, które znikną z historii) jest możliwe. Zwraca (False, powód) albo
    (True, None). Założenie przedmiotu nie blokuje cofania (rozdz. 16.3)."""
    st = state(rpg)
    for s in srcs:
        why = reward_lock(st, s)
        if why:
            return False, f"Nie można cofnąć: {why}."
    return True, None


def reverse_missing(rpg, history_eids, now=None):
    """Nagrody, których wpisu źródłowego nie ma już w historii (cofnięty tutaj albo na drugim urządzeniu): cofnięcie,
    jeżeli są nienaruszone. Gdy nie da się ich cofnąć (np. sprzedane po cofnięciu na drugim telefonie) - zostają,
    a konflikt trafia do rpg["conflicts"]. Zwraca listę cofniętych źródeł."""
    st = state(rpg)
    done = []
    for src, e in list(st["rewards"].items()):
        if src in history_eids:
            continue
        why = reward_lock(st, src)
        if why:
            if not any(c.get("src") == src for c in rpg.get("conflicts", [])):
                rpg.setdefault("conflicts", []).append(dict(src=src, why=why, at=now or now_iso()))
            continue
        add_event(rpg, dict(t="reverse", id="rv:" + src, ref=e["id"], at=now or now_iso()))
        done.append(src)
    if done:
        for slot, v in list((rpg.get("equipment") or {}).items()):     # zdjęte przy cofnięciu
            iid = (v or {}).get("iid")
            if iid and iid not in state(rpg)["items"]:
                rpg["equipment"][slot] = {"iid": None, "at": now or now_iso()}
        touch(rpg)
    return done


# ------------------------------------------------------------------------------------------------
#  ŁĄCZENIE DANYCH Z DRUGIEGO URZĄDZENIA (rozdz. 16.9, 22.10)
# ------------------------------------------------------------------------------------------------
def merge(local, remote):
    """Łączy stan RPG dwóch urządzeń: suma zdarzeń po id (te same nagrody i zakupy liczone raz, sprzedaż na jednym
    urządzeniu wygrywa ze starszym widokiem z drugiego), wyposażenie i wygląd - nowsza zmiana wygrywa, flagi - suma."""
    if not isinstance(local, dict):
        return copy.deepcopy(remote) if isinstance(remote, dict) else None
    if not isinstance(remote, dict):
        return copy.deepcopy(local)
    out = copy.deepcopy(remote)
    ensure({"rpg": out})
    out["activatedAt"] = min(x for x in (local.get("activatedAt"), remote.get("activatedAt")) if x) \
        if local.get("activatedAt") or remote.get("activatedAt") else now_iso()
    seen = {e["id"] for e in out["events"]}
    for e in local.get("events", []):
        if e.get("id") not in seen:
            out["events"].append(copy.deepcopy(e))
            seen.add(e["id"])
    out["events"].sort(key=_ev_key)
    out["seq"] = max([int(local.get("seq", 0) or 0), int(out.get("seq", 0) or 0)] +
                     [int(e.get("n", 0) or 0) for e in out["events"]])
    for slot, v in (local.get("equipment") or {}).items():
        rv = out["equipment"].get(slot)
        if not rv or (v or {}).get("at", "") > (rv or {}).get("at", ""):
            out["equipment"][slot] = copy.deepcopy(v)
    lc, rc = local.get("cosmetics") or {}, out.get("cosmetics") or {}
    if lc.get("at", "") > rc.get("at", ""):
        out["cosmetics"] = copy.deepcopy(lc)
    out["flags"] = {**(local.get("flags") or {}), **{k: v for k, v in (out.get("flags") or {}).items() if v}}
    out["merchant"]["lastDate"] = max(local.get("merchant", {}).get("lastDate", ""), out["merchant"].get("lastDate", ""))
    seen_c = {(c.get("src"), c.get("why")) for c in out.get("conflicts", [])}
    for c in local.get("conflicts", []):
        if (c.get("src"), c.get("why")) not in seen_c:
            out["conflicts"].append(copy.deepcopy(c))
    st = state(out)
    if st["debt"] > 0 and not any(c.get("why") == "debt" for c in out["conflicts"]):
        out["conflicts"].append(dict(src="", why="debt", at=now_iso(),
                                     text=f"Na obu telefonach wydano te same monety - brak monet: {st['debt']}."))
    touch(out)
    return out


# ------------------------------------------------------------------------------------------------
#  KOLEKCJA
# ------------------------------------------------------------------------------------------------
def collection_summary(rpg):
    st = state(rpg)
    disc = st["discovered"]
    cats = {}
    total_q = 0
    for d in I.DEFS.values():
        c = cats.setdefault(d["category"], dict(defs=0, defs_found=0, q=0, q_found=0))
        qs = d["qualities"]
        c["defs"] += 1
        c["q"] += len(qs)
        total_q += len(qs)
        found = [q for q in qs if (d["id"], q) in disc]
        c["q_found"] += len(found)
        c["defs_found"] += 1 if found else 0
    found_q = sum(c["q_found"] for c in cats.values())
    return dict(defs=len(I.DEFS), defs_found=sum(c["defs_found"] for c in cats.values()), q=total_q, q_found=found_q,
                pct=100.0 * found_q / total_q if total_q else 0.0, cats=cats)
