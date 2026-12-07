# -*- coding: utf-8 -*-
"""
FitRPG v3.0 - WŁASNE DUNGEONY (v3.0 Beta 1.11, etap P3 specyfikacji wybranych funkcji, rozdz. 13).

Szablon to lekki wpis w rpg["customDungeons"][id] (poza dziennikiem RPG, rozdz. 16.2):
    {"id", "n": nazwa, "d": opis, "c": kategoria, "s": [[id ćwiczenia, serie, ilość], ...], "src": "own"/"imp",
     "o": pseudonim autora (opcjonalnie, tylko z importu), "cr": utworzony, "at": zmieniony, "h": skrót treści, "v"}
Usunięcie = tombstone {"id", "del": 1, "at"} - łączenie danych z drugiego telefonu nie przywraca usuniętego szablonu.
Etapy są wyłącznie z istniejącej bazy ćwiczeń (C.EX_BY_ID); brak ręcznego XP, monet, łupu, mnożników i poziomu.

Poziom (Brąz-Elita) jest liczony ZAWSZE dla aktualnego profilu: suma szacunków Engine.evaluate(..., ideal=True) etapów
(C.dg_max_base - bez zapisu czegokolwiek) porównana z wbudowanymi dungeonami tego samego profilu (mediana każdego
poziomu = kotwica, progi pomiędzy). Ocena jest normalizowana liczbą etapów (x sqrt(5 / liczba etapów)), żeby 8 lekkich
etapów nie dawało automatycznie Elity, a 8 etapów nadal było cięższe niż 2 o podobnej intensywności. Poziom autora nie
ma znaczenia - eksport go nie zawiera.

Przejście korzysta z istniejącego mechanizmu dungeonów (fitrpg_core: custom_dungeon_start, dungeon_stage,
dungeon_finish): etapy to zwykłe wpisy treningowe, premia za ukończenie i łup RPG - jak w dungeonie tego poziomu,
ale tylko za 1 własny dungeon dziennie (wspólnie dla wszystkich szablonów, rozdz. 13.9).
"""
import base64
import copy
import gzip
import hashlib
import json
import math
import secrets
import statistics

import fitrpg_core as C
import fitrpg_rpg_balans as B
import fitrpg_rpg_storage as R

PREFIX = "FDG1."                       # kod QR szablonu: FDG1.<base64url(gzip(json))>
FILE_FORMAT = "FITRPG_DUNGEON"


class TemplateError(ValueError):
    """Błąd szablonu z komunikatem dla użytkownika."""


# ------------------------------------------------------------------------------------------------
#  ETAPY: tryb ćwiczenia, jednostki, zakresy, czas
# ------------------------------------------------------------------------------------------------
def _akey(ex):
    return "Ekm" if ex.mode == "E" and ex.dunit == "km" else "Em" if ex.mode == "E" else ex.mode


def unit(ex):
    return {"R": "powt.", "H": "s", "C": "min", "Ekm": "km", "Em": "m", "D": "m"}[_akey(ex)]


def fixed_sets(ex):
    """Cardio minutowe i dystans - zawsze jedna seria (jak we wbudowanych dungeonach)."""
    return ex.mode in ("C", "E")


def stage_default(ex):
    lo, hi, amt, sets = B.CDG_AMOUNT[_akey(ex)]
    if ex.mode == "R" and ex.f == 0:
        amt = 8                                           # ćwiczenie z ciężarem - mniej powtórzeń
    return [ex.id, 1 if fixed_sets(ex) else sets, amt]


def clean_stage(raw):
    """[id ćwiczenia, serie, ilość] po sprawdzeniu typów i zakresów (TemplateError z opisem)."""
    try:
        ex_id, sets, amt = int(raw[0]), int(raw[1]), float(raw[2])
    except (TypeError, ValueError, IndexError):
        raise TemplateError("Nieprawidłowy etap.")
    ex = C.EX_BY_ID.get(ex_id)
    if ex is None:
        raise TemplateError(f"Ćwiczenia nr {ex_id} nie ma w bazie tej wersji aplikacji.")
    lo, hi, _, _ = B.CDG_AMOUNT[_akey(ex)]
    if fixed_sets(ex):
        sets = 1
    if not B.CDG_SETS[0] <= sets <= B.CDG_SETS[1]:
        raise TemplateError(f"{ex.name}: liczba serii {B.CDG_SETS[0]}-{B.CDG_SETS[1]}.")
    if amt != amt or not lo <= amt <= hi:
        raise TemplateError(f"{ex.name}: ilość {C.fmt(lo)}-{C.fmt(hi)} {unit(ex)}.")
    amt = round(amt, 1) if _akey(ex) == "Ekm" else int(round(amt))
    return [ex.id, sets, amt]


def stage_dict(s):
    return dict(ex=int(s[0]), sets=int(s[1]), amt=s[2])


def stage_seconds(s):
    """Szacowany czas etapu w sekundach (z przerwami) - do limitu 8-90 min i podglądu."""
    ex, st = C.EX_BY_ID[int(s[0])], stage_dict(s)
    n, a = st["sets"], float(st["amt"])
    if ex.mode == "R":
        return n * (a * 3.0 + 75)
    if ex.mode == "H":
        return n * (a + 60)
    if ex.mode == "C":
        return a * 60 + 60
    if ex.mode == "E":
        return C.dg_stage_time(ex, st) + 60
    return n * (a / (ex.vref or 1.2) + 75)


def minutes(stages):
    return int(round(sum(stage_seconds(s) for s in stages) / 60.0))


# ------------------------------------------------------------------------------------------------
#  SZABLON: walidacja, skrót treści, zapis, usunięcie, kopia
# ------------------------------------------------------------------------------------------------
def _txt(v, n):
    return " ".join(str(v or "").replace("<", "").replace(">", "").split())[:n]


def content_hash(n, d, c, s):
    raw = json.dumps([n, d, c, [list(x) for x in s]], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def clean(t):
    """Szablon po walidacji: (dict n/d/c/s, lista błędów). Błędy zwykłe (do pokazania w kreatorze), bez wyjątków."""
    errs = []
    if not isinstance(t, dict):
        return None, ["Nieprawidłowy szablon."]
    n = _txt(t.get("n"), B.CDG_NAME_MAX)
    d = _txt(t.get("d"), B.CDG_DESC_MAX)
    c = t.get("c") if t.get("c") in B.CDG_CATS else B.CDG_CATS[-1]
    if not n:
        errs.append("Podaj nazwę dungeonu.")
    stages = []
    raw = t.get("s") if isinstance(t.get("s"), list) else []
    for k, s in enumerate(raw[:B.CDG_STAGES[1] + 1]):
        try:
            stages.append(clean_stage(s))
        except TemplateError as e:
            errs.append(f"Etap {k + 1}: {e}")
    if len(raw) < B.CDG_STAGES[0]:
        errs.append(f"Dodaj co najmniej {B.CDG_STAGES[0]} etapy.")
    if len(raw) > B.CDG_STAGES[1]:
        errs.append(f"Najwyżej {B.CDG_STAGES[1]} etapów.")
    for ex_id in {s[0] for s in stages}:
        if sum(1 for s in stages if s[0] == ex_id) > B.CDG_SAME_EX:
            errs.append(f"{C.EX_BY_ID[ex_id].name}: najwyżej {B.CDG_SAME_EX} etapy z tym samym ćwiczeniem.")
    if stages and not errs:
        m = minutes(stages)
        if not B.CDG_MINUTES[0] <= m <= B.CDG_MINUTES[1]:
            errs.append(f"Szacowany czas {m} min - dungeon musi trwać {B.CDG_MINUTES[0]}-{B.CDG_MINUTES[1]} min.")
    return dict(n=n, d=d, c=c, s=stages), errs


def active(rpg):
    return {k: v for k, v in (rpg.get("customDungeons") or {}).items() if isinstance(v, dict) and not v.get("del")}


def get(rpg, tid):
    t = (rpg.get("customDungeons") or {}).get(str(tid))
    return t if isinstance(t, dict) and not t.get("del") else None


def new_id():
    return "cd" + secrets.token_hex(5)


def save(rpg, raw, tid=None, now=None, src="own", owner="", new_tid=None):
    """Nowy szablon (tid=None; new_tid - id z importu) albo zmiana istniejącego. Zwraca (True, id) albo (False, komunikat)."""
    t, errs = clean(raw)
    if errs:
        return False, errs[0]
    box = rpg.setdefault("customDungeons", {})
    at = now or R.now_iso()
    old = get(rpg, tid) if tid else None
    if tid and old is None:
        return False, "Tego dungeonu już nie ma (usunięty, także na drugim telefonie)."
    if old is None and len(active(rpg)) >= B.CDG_MAX:
        return False, f"Masz już {B.CDG_MAX} własnych dungeonów - usuń któryś, żeby dodać nowy."
    tid = tid or new_tid or new_id()
    rec = dict(id=tid, n=t["n"], d=t["d"], c=t["c"], s=t["s"], src=(old or {}).get("src", src),
               cr=(old or {}).get("cr", at), at=at, h=content_hash(t["n"], t["d"], t["c"], t["s"]), v=B.CDG_VERSION)
    o = (old or {}).get("o") or _txt(owner, 20)
    if o:
        rec["o"] = o
    box[tid] = rec
    R.touch(rpg)
    return True, tid


def delete(rpg, tid, now=None):
    if get(rpg, tid) is None:
        return False, "Tego dungeonu już nie ma."
    rpg["customDungeons"][str(tid)] = dict(id=str(tid), **{"del": 1}, at=now or R.now_iso())
    R.touch(rpg)
    return True, str(tid)


def duplicate(rpg, tid, now=None):
    t = get(rpg, tid)
    if t is None:
        return False, "Tego dungeonu już nie ma."
    name = _txt(t["n"], B.CDG_NAME_MAX - 7) + " (kopia)"
    return save(rpg, dict(n=name, d=t["d"], c=t["c"], s=copy.deepcopy(t["s"])), None, now, "own")


def broken(t):
    """Etapy, których nie da się odtworzyć w tej wersji (ćwiczenie usunięte z bazy) - numery od 1."""
    return [k + 1 for k, s in enumerate(t.get("s") or []) if C.EX_BY_ID.get(int(s[0])) is None]


# ------------------------------------------------------------------------------------------------
#  UDOSTĘPNIANIE: kod QR i plik - tylko definicja (bez historii, XP, poziomu, ekwipunku i danych profilu)
# ------------------------------------------------------------------------------------------------
def package(t):
    p = dict(format=FILE_FORMAT, v=B.CDG_VERSION, id=t["id"], n=t["n"], d=t["d"], c=t["c"], s=t["s"])
    p["h"] = content_hash(t["n"], t["d"], t["c"], t["s"])
    return p


def export_qr(t):
    raw = json.dumps(package(t), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return PREFIX + base64.urlsafe_b64encode(gzip.compress(raw, mtime=0)).decode("ascii").rstrip("=")


def export_file(t):
    return json.dumps(package(t), ensure_ascii=False, indent=1)


def decode(text):
    """Tekst z kodu QR albo z pliku -> paczka (dict). TemplateError przy złym formacie. Bez wykonywania czegokolwiek."""
    s = str(text or "").strip()
    if len(s) > B.CDG_IMPORT_MAX:
        raise TemplateError("Plik albo kod jest za duży jak na szablon dungeonu.")
    try:
        if s.startswith(PREFIX):
            b = s[len(PREFIX):]
            raw = gzip.decompress(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
            if len(raw) > B.CDG_IMPORT_MAX:
                raise TemplateError("Kod jest za duży jak na szablon dungeonu.")
            p = json.loads(raw.decode("utf-8"))
        else:
            p = json.loads(s)
    except TemplateError:
        raise
    except Exception:
        raise TemplateError("To nie jest kod ani plik własnego dungeonu FitRPG.")
    if not isinstance(p, dict) or p.get("format") != FILE_FORMAT:
        raise TemplateError("To nie jest kod ani plik własnego dungeonu FitRPG.")
    if not isinstance(p.get("v"), int) or p["v"] > B.CDG_VERSION:
        raise TemplateError("Szablon pochodzi z nowszej wersji aplikacji - zaktualizuj FitRPG.")
    return p


def import_text(rpg, text, now=None):
    """Import szablonu (kod QR albo plik). Zwraca dict(ok, id, dup, renamed, error). Wartości XP, nagród, poziomu
    itp. z pliku są pomijane - liczy je zawsze ten telefon. Ten sam szablon (ta sama treść) nie jest dublowany;
    szablon o zajętym id i innej treści dostaje nowe id (nic nie jest nadpisywane)."""
    try:
        p = decode(text)
    except TemplateError as e:
        return dict(ok=False, error=str(e))
    miss = broken(p) if isinstance(p.get("s"), list) else []
    if miss:
        return dict(ok=False, error=f"Szablon wymaga aktualizacji - etap {', '.join(map(str, miss))}: ćwiczenia nie ma "
                                    f"w bazie tej wersji aplikacji.")
    t, errs = clean(p)
    if errs:
        return dict(ok=False, error="Szablon jest nieprawidłowy: " + errs[0])
    if p.get("h") and p["h"] != content_hash(t["n"], t["d"], t["c"], t["s"]):
        return dict(ok=False, error="Szablon jest uszkodzony (suma kontrolna się nie zgadza).")
    h = content_hash(t["n"], t["d"], t["c"], t["s"])
    for k, v in active(rpg).items():
        if v.get("h") == h:
            return dict(ok=True, id=k, dup=True)
    tid = str(p.get("id") or "")
    renamed = False
    if not (tid.startswith("cd") and len(tid) <= 16 and tid[2:].isalnum()) or tid in (rpg.get("customDungeons") or {}):
        tid, renamed = None, bool(tid)
    ok, res = save(rpg, t, None, now, "imp", p.get("o", ""), new_tid=tid)
    if not ok:
        return dict(ok=False, error=res)
    return dict(ok=True, id=res, dup=False, renamed=renamed)


# ------------------------------------------------------------------------------------------------
#  OSOBISTY POZIOM (rozdz. 13.5-13.8)
# ------------------------------------------------------------------------------------------------
def _score(base, n):
    return float(base) * math.sqrt(B.CDG_STAGE_NORM / max(1, n))


def anchors(est):
    """Kotwice poziomów 0-5 dla profilu: mediana znormalizowanej oceny wbudowanych dungeonów każdego poziomu.
    est(dg) - szacunek XP etapów wbudowanego dungeonu (C.dg_max_base, w aplikacji z pamięci podręcznej)."""
    per = {t: [] for t in range(6)}
    for dg in C.DUNGEONS:
        per[dg["tier"]].append(_score(est(dg), len(dg["stages"])))
    a = [statistics.median(per[t]) if per[t] else 0.0 for t in range(6)]
    for t in range(1, 6):                                # progi zawsze rosnące
        a[t] = max(a[t], a[t - 1] * 1.05, 1e-6)
    return a


def tier_for(score, a):
    return sum(1 for t in range(1, 6) if score >= math.sqrt(max(1e-9, a[t - 1] * a[t])))


def personal(data, engine, stages, est):
    """Ocena szablonu dla aktualnego profilu: poziom, szacunek XP etapów, ocena znormalizowana, czas, czy wstępna
    (ćwiczenie bez historii - szacunek z profilu, jak przy pierwszym wpisie)."""
    dg = {"stages": [stage_dict(s) for s in stages]}
    base = C.dg_max_base(data, engine, dg)
    a = anchors(est)
    sc = _score(base, len(stages))
    tier = tier_for(sc, a)
    done = {h.get("ex") for h in data.get("history", [])}
    prelim = any(int(s[0]) not in done for s in stages)
    return dict(tier=tier, tname=C.TIER_NAMES[tier], base=int(base), xp=int(round(base * C.DG_MULT[tier])),
                score=round(sc, 1), minutes=minutes(stages), prelim=prelim,
                pv=f"{len(data.get('history', []))}:{int(round(data.get('total_xp', 0)))}")


def run_def(t, ev):
    """Niezmienna kopia szablonu do przejścia (run["cdg"]) - z poziomem ze snapshotu oceny na starcie."""
    return dict(id="cu:" + t["id"], tid=t["id"], name=t["n"], base=t["n"], cat=t["c"], gear="własny dungeon",
                tier=int(ev["tier"]), stages=[stage_dict(s) for s in t["s"]], est=ev["base"], dur=ev["minutes"],
                bal=B.BALANCE_VERSION, pv=ev["pv"], v=B.CDG_VERSION, custom=True)


def reward_used(data, day):
    """Czy dziś odebrano już nagrodę za własny dungeon (wspólny limit dla wszystkich szablonów)."""
    return C.custom_reward_used(data, day)
