# -*- coding: utf-8 -*-
"""
FitRPG - OCENA RZETELNOŚCI WPISÓW (v3.0 Beta 1.12, prośba użytkownika i jego specyfikacja „Sygnały rzetelności”).

Ukryty system - bez ustawień i bez osobnego ekranu. Liczony za każdym razem z samej historii (nic nie jest zapisywane
w danych profilu poza pomiarem czasu dungeonu), więc oznaczenie znika samo, gdy podejrzane wpisy zostaną cofnięte -
nie da się go zdjąć inaczej. Nie zmienia XP, poziomów, rekordów, odznak, zadań ani nagród RPG - tylko oznacza.

SYGNAŁY (każdy: poziom pewności, waga, identyfikator incydentu, czy może SAM przesądzić o czerwonym dniu):
  A  czas przejścia dungeonu krótszy niż fizyczne minimum etapów (czas mierzy rdzeń w Pythonie - run_id, start
     i czasy etapów w danych profilu, nie czas z interfejsu); ostatni etap pominięty (bywa zaznaczany przed wykonaniem);
     działa też po poddaniu się i po cofnięciu samego wpisu ukończenia (czas każdego etapu jest też we wpisie etapu);
  B  skrajnie dużo dungeonów jednego dnia - oceniane łącznie z czasem, XP, poziomami i sygnałem A;
  C  skrajnie wysokie XP z SAMYCH ćwiczeń jednego dnia (bez premii za dungeony, rekordy i zadania) + próg względem
     własnej historii (mediana i 90. percentyl z 90 dni) - sam nigdy nie jest oskarżeniem;
  D  nakładające się w czasie przejścia dungeonów (po znacznikach czasu, nie po dacie; niejednoznaczne - pomijane);
  E  pomocnicze anomalie wpisów: wartości ponad rekordy świata, data sprzeczna z czasem zapisu, seria skrajnych wpisów
     w krótkim oknie, powtarzane identyczne skrajne wpisy - NIGDY same nie dają czerwonego statusu;
  T  dzień, w którym sam minimalny czas pracy (bez przerw) przekracza dobę - fizyczna niemożliwość.
Czego system NIE robi: nie porównuje wyników z rekordami w aplikacji (skok rekordu, start osoby zaawansowanej,
szybki progres są w porządku), nie ocenia odstępów między zwykłymi wpisami, liczby wpisów ani serii (wpisywanie po
treningu, zbiorczo albo „na zapas” jest w porządku).
ŁĄCZENIE: ryzyko dnia = 1 - Π(1 - waga) incydentów dnia. Dzień czerwony, gdy ryzyko >= RED_RISK i jest incydent,
który może przesądzić sam (A >= mocny, C >= mocny z innymi anomaliami, D, T, B bardzo mocny). Profil nierzetelny, gdy
ma choć jeden czerwony dzień. Czerwone są wpisy z incydentów czerwonych dni.
"""
import bisect
import copy
import statistics
from datetime import date, datetime, timedelta

import fitrpg_core as C

VERSION = 1
LEVELS = {"very_weak": .05, "weak": .15, "moderate": .35, "strong": .65, "very_strong": 1.0}
P = dict(                     # wszystkie progi i wagi w jednym miejscu (specyfikacja: nie na sztywno w funkcjach)
    red_risk=.60,
    # A - minimalny czas fizycznego wykonania (celowo bardzo niski)
    rep_s=.35, set_s=6.0, hold_k=.80, cardio_k=.75, stage_s=5.0, dist_speed_x=3.0, a_min_need=60.0,
    a_bands=((1.20, None), (1.00, "very_weak"), (.80, "moderate"), (.60, "strong"), (0.0, "very_strong")),
    # B - dungeony jednego dnia
    b_weak=4, b_mod=7, b_strong=11, b_top_vs=12, b_time_h=4.0, b_real_h=8.0,
    # C - XP z ćwiczeń jednego dnia
    c_weak=15000, c_mod=20000, c_strong=30000, c_vs=60000, c_dg=7,
    c_window=90, c_min_days=10, c_med_x=2.0, c_p90_x=4.0, c_adapt_min=8000,
    # D - nakładanie się przejść
    d_overlap_s=60.0,
    # E - wartości ponad rekordy świata (zapas ok. 30-50% ponad rekordy)
    lift_x=3.5, lift_x_machine=4.5, reps_bw_x=40, reps_bw_min=300, hold_max=10 * 3600, cardio_max=20 * 3600,
    dist_max=1_200_000, speed_run_x=2.8, speed_x=3.0, speed_d_x=2.2, speed_min_dist=1000, carry_x=4.0,
    e_burst_n=5, e_burst_s=900, e_repeat_days=3, e_future_days=1,
    # T - minimalny łączny czas pracy dnia
    t_day_h=22.0, t_strength_h=8.0,
)
SOLO = {"A": {"strong", "very_strong"}, "C": {"strong", "very_strong"}, "D": {"strong", "very_strong"},
        "T": {"strong", "very_strong"}, "B": {"very_strong"}, "E": set()}
REASONS = {
    "A": "dungeon ukończony szybciej, niż fizycznie da się wykonać jego etapy",
    "B": "nierealna liczba dungeonów jednego dnia",
    "C": "nierealna ilość XP z ćwiczeń jednego dnia",
    "Cad": "dzień wielokrotnie ponad Twoją zwykłą aktywność",
    "D": "przejścia dungeonów nakładające się w czasie",
    "T": "nierealny łączny czas wysiłku jednego dnia",
    "ciezar": "ciężar ponad rekordy świata", "powt": "liczba powtórzeń w jednej serii ponad ludzkie możliwości",
    "izo": "czas utrzymania pozycji ponad rekordy świata", "cardio": "czas albo dystans cardio ponad ludzkie możliwości",
    "tempo": "tempo szybsze niż rekordy świata", "data": "data wpisu późniejsza niż chwila zapisu",
    "seria": "wiele skrajnych wpisów w krótkim czasie", "powtorka": "ten sam skrajny wpis w wielu dniach",
    "dg_dubel": "ten sam dungeon ukończony kilka razy jednego dnia",
}

_REF, _MEMO = {}, {"key": None, "res": None}


# ------------------------------------------------------------------------------------------------
#  pomocnicze
# ------------------------------------------------------------------------------------------------
def _ref_engine(profile):
    """Wzorzec osoby tej samej płci i masy (wiek 25), bez historii - do progów „ponad rekordy świata”."""
    sex = "K" if profile.get("sex") == "K" else "M"
    try:
        bw = max(40.0, min(250.0, float(profile.get("weight") or 80)))
    except (TypeError, ValueError):
        bw = 80.0
    key = (sex, round(bw))
    if key not in _REF:
        if len(_REF) > 16:
            _REF.clear()
        d = copy.deepcopy(C.DEFAULT_DATA)
        try:
            h = float(profile.get("height") or 175)
        except (TypeError, ValueError):
            h = 175.0
        d["profile"].update(configured=True, sex=sex, weight=bw, age=25, height=h)
        _REF[key] = C.Engine(C.MemStore(d))
    return _REF[key], bw


def _sets(h):
    out = []
    for s in h.get("sets") or []:
        try:
            out.append((max(0, int(s.get("reps", 0) or 0)), max(0.0, float(s.get("kg", 0) or 0)),
                        max(0.0, float(s.get("t", 0) or 0)), max(0.0, float(s.get("d", 0) or 0))))
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def _f(x, default=0.0):
    try:
        v = float(x)
        return v if v == v else default
    except (TypeError, ValueError):
        return default


def min_seconds(ex, sets):
    """Konserwatywny minimalny czas fizycznego wykonania wpisu (specyfikacja 3.1): powtórzenia 0,35 s + 6 s na serię,
    izometria 80% czasu, cardio i dystans 75% czasu (bez czasu - dystans w trzykrotnym tempie wzorcowym);
    przy ćwiczeniach mieszanych - większa z dolnych granic. Bez wniosków z samego ciężaru."""
    t = 0.0
    for reps, kg, tt, d in sets:
        if ex.mode == "R":
            t += reps * P["rep_s"] + P["set_s"]
        elif ex.mode == "H":
            t += P["hold_k"] * tt
        elif ex.mode == "C":
            t += P["cardio_k"] * tt
        else:
            by_t = P["cardio_k"] * tt
            by_d = d / (ex.vref * P["dist_speed_x"]) if ex.vref and d > 0 else 0.0
            t += max(by_t, by_d, P["set_s"] if ex.mode == "D" else 0.0)
    return t


def impossible(ex, sets, ref, bw):
    """Kody wartości ponad ludzkie możliwości w jednym wpisie (sygnał E - tylko pomocniczy)."""
    out = set()
    if ex.mode == "R":
        for reps, kg, _, _ in sets:
            if ex.f > 0 and kg <= 0:
                if reps > max(P["reps_bw_x"] * (ex.r_ref or 10), P["reps_bw_min"]):
                    out.add("powt")
                continue
            if kg <= 0 or ex.load_semantics == "band":
                continue
            r1 = ref.ref_1rm(ex)
            if r1 <= 0:
                continue
            load = ex.f * bw + kg if ex.f > 0 else kg
            w = r1 * (P["lift_x_machine"] if ex.load_semantics == "machine_stack" else P["lift_x"])
            if load > w or (ex.f == 0 and load >= .3 * w and reps > 2 * 30 * (w / load - 1) + 10):
                out.add("ciezar")
    elif ex.mode == "H":
        if any(tt > P["hold_max"] for _, _, tt, _ in sets):
            out.add("izo")
    elif ex.mode == "C":
        if sum(tt for _, _, tt, _ in sets) > P["cardio_max"]:
            out.add("cardio")
    else:
        if sum(d for _, _, _, d in sets) > P["dist_max"] or sum(tt for _, _, tt, _ in sets) > P["cardio_max"]:
            out.add("cardio")
        for _, kg, tt, d in sets:
            if ex.vref and tt > 0 and d >= (P["speed_min_dist"] if ex.mode == "E" else 500):
                k = P["speed_d_x"] if ex.mode == "D" else P["speed_run_x"] if ex.vref < 4 else P["speed_x"]
                if d / tt > k * ex.vref:
                    out.add("tempo")
            if ex.mode == "D" and ex.wref and kg > P["carry_x"] * ex.wref * bw:
                out.add("ciezar")
    return out


def _dg_tier(h):
    dg = C.DUNGEON_BY_ID.get(h.get("dungeon"))
    if dg:
        return dg["tier"]
    try:
        return int(h.get("dg_tier", 0) or 0)
    except (TypeError, ValueError):
        return 0


def _ts(h):
    try:
        return datetime.fromisoformat(str(h.get("ts", ""))[:19])
    except ValueError:
        return None


def _rank(level):
    return list(LEVELS).index(level) if level in LEVELS else -1


# ------------------------------------------------------------------------------------------------
#  analiza
# ------------------------------------------------------------------------------------------------
def analyze(data):
    """{"v", "unreliable", "days": {dzień: [kody]}, "entries": {indeks: [kody]} (czerwone),
        "soft": {indeks: [kody]} (pomocnicze - do sprawdzenia, nie czerwone), "incidents": [...], "n_entries", "n_days"}."""
    hist = data.get("history") or []
    prof = data.get("profile") or {}
    key = (id(hist), len(hist), hist[-1].get("ts", "") if hist else "", round(_f(data.get("total_xp")), 2),
           prof.get("sex"), prof.get("weight"), prof.get("height"))
    if _MEMO["key"] == key:
        return _MEMO["res"]
    ref, bw = _ref_engine(prof)
    inc = []

    def add(sig, level, day, entries, why, ident):
        if level:
            inc.append(dict(id=f"{sig}:{ident}", sig=sig, level=level, w=LEVELS[level],
                            solo=level in SOLO.get(sig, set()), day=day, entries=sorted(set(entries)), why=why))

    by_day, secs, strength, exxp, imp = {}, {}, {}, {}, {}
    for i, h in enumerate(hist):
        d = h.get("date", "")
        by_day.setdefault(d, []).append(i)
        ex = C.EX_BY_ID.get(h.get("ex"))
        if ex is None or not h.get("sets"):
            continue
        sets = _sets(h)
        secs[i] = min_seconds(ex, sets)
        strength[i] = secs[i] if ex.mode in ("R", "H") else 0.0
        exxp[d] = exxp.get(d, 0.0) + _f(h.get("xp"))
        r = impossible(ex, sets, ref, bw)
        if r:
            imp[i] = r
    runs = {}                                   # run_id -> indeksy etapów (tylko przejścia z run_id - od Bety 1.12)
    for i, h in enumerate(hist):
        if h.get("ex") and h.get("dungeon") and h.get("run"):
            runs.setdefault(h["run"], []).append(i)
    # --- A: czas przejścia (przejścia z run_id i pewnym pomiarem, co najmniej 2 etapy). Ukończone - czasy etapów z wpisu
    # ukończenia; poddane albo z cofniętym wpisem ukończenia - z czasów zapisanych we wpisach etapów (dg_at). Ostatni etap
    # nie jest liczony (można go wpisać zawczasu / na zapas). ---
    a_day = {}
    dg_need, dg_real = {}, {}
    comp_of = {}
    for i, h in enumerate(hist):
        if C.Engine.is_dungeon_bonus(h) and h.get("run") and h.get("dg_time") is not None:
            comp_of[h["run"]] = i
            st = runs.get(h["run"], [])
            d = h.get("date", "")
            dg_need[d] = dg_need.get(d, 0.0) + sum(secs.get(j, 0.0) for j in st) + P["stage_s"] * len(st)
            dg_real[d] = dg_real.get(d, 0.0) + _f(h.get("dg_time"))
    for rid, st in runs.items():
        st = sorted(st, key=lambda j: (_f(hist[j].get("stage")), hist[j].get("ts", "")))
        ci = comp_of.get(rid)
        hc = hist[ci] if ci is not None else None
        if len(st) < 2 or (hc is not None and hc.get("dg_unc")) or any(hist[j].get("dg_unc") for j in st):
            continue
        need = sum(secs.get(j, 0.0) for j in st[:-1]) + P["stage_s"] * (len(st) - 1)
        if need < P["a_min_need"]:
            continue
        marks = hc.get("dg_st") if hc is not None and isinstance(hc.get("dg_st"), list) else []
        if len(marks) >= len(st) - 1:
            took = _f(marks[len(st) - 2])
        elif hist[st[-2]].get("dg_at") is not None:
            took = _f(hist[st[-2]].get("dg_at"))
        elif hc is not None:
            took = _f(hc.get("dg_time"))
        else:
            continue                                     # brak pomiaru - nic nie wiadomo
        ratio = took / need
        level = next(lv for lim, lv in P["a_bands"] if ratio >= lim)
        d = (hc if hc is not None else hist[st[-1]]).get("date", "")
        add("A", level, d, st + ([ci] if ci is not None else []), "A", rid)
        if level and _rank(level) > _rank(a_day.get(d)):
            a_day[d] = level
    # --- D: nakładanie się przejść (znaczniki czasu; tylko pewne pomiary z tego samego urządzenia) ---
    iv = []
    for i, h in enumerate(hist):
        if C.Engine.is_dungeon_bonus(h) and h.get("run") and h.get("dg_t0") is not None and not h.get("dg_unc"):
            t0 = _f(h.get("dg_t0"))
            iv.append((t0, t0 + _f(h.get("dg_time")), h.get("dg_dev", ""), h["run"], i, h.get("date", "")))
    iv.sort()
    for k, a in enumerate(iv):
        for b in iv[k + 1:]:
            if b[0] >= a[1]:
                break
            if a[3] != b[3] and a[2] == b[2] and min(a[1], b[1]) - b[0] > P["d_overlap_s"]:
                add("D", "strong", b[5], runs.get(a[3], []) + runs.get(b[3], []) + [a[4], b[4]], "D", f"{a[3]}-{b[3]}")
    # --- dni: B, C, T i pomocnicze E ---
    days_sorted = sorted(d for d in exxp if exxp[d] >= C.REG_MIN_XP)
    vals = [exxp[d] for d in days_sorted]
    for d, idx in by_day.items():
        comp = [j for j in idx if C.Engine.is_dungeon_bonus(hist[j])]
        n, top = len(comp), sum(1 for j in comp if _dg_tier(hist[j]) >= 4)
        x = exxp.get(d, 0.0)
        a_lv = a_day.get(d)
        dg_entries = [j for j in idx if hist[j].get("dungeon")]
        ex_entries = [j for j in idx if hist[j].get("ex")]
        t_imp = (sum(secs.get(j, 0.0) for j in idx) > P["t_day_h"] * 3600 or
                 sum(strength.get(j, 0.0) for j in idx) > P["t_strength_h"] * 3600)
        if t_imp:
            add("T", "strong", d, ex_entries, "T", d)
        time_extreme = dg_need.get(d, 0.0) >= P["b_time_h"] * 3600 or dg_real.get(d, 0.0) >= P["b_real_h"] * 3600
        other = _rank(a_lv) >= _rank("moderate") or x >= P["c_mod"] or t_imp
        if top >= P["b_top_vs"] and _rank(a_lv) >= _rank("strong"):
            b = "very_strong"
        elif n >= P["b_strong"]:
            b = "strong"
        elif n >= P["b_mod"]:
            b = "moderate" if other else "weak"
        elif n >= P["b_weak"]:
            b = "weak" if (time_extreme and x >= P["c_mod"]) else None
        else:
            b = None
        add("B", b, d, dg_entries, "B", d)
        # C - absolutne progi XP z ćwiczeń
        if x >= P["c_vs"] and _rank(a_lv) >= _rank("strong"):
            c = "very_strong"
        elif x > P["c_strong"]:
            c = "strong" if (n >= P["c_dg"] or _rank(a_lv) >= _rank("moderate") or t_imp) else "moderate"
        elif x >= P["c_mod"]:
            c = "moderate"
        elif x >= P["c_weak"]:
            c = "weak"
        else:
            c = None
        add("C", c, d, ex_entries, "C", d)
        # C - względem własnej historii (mediana i 90. percentyl z poprzednich 90 dni; nowy profil - pomijane)
        if x >= P["c_adapt_min"]:
            lo = bisect.bisect_left(days_sorted, (date.fromisoformat(d) - timedelta(days=P["c_window"])).isoformat()) if d else 0
            hi = bisect.bisect_left(days_sorted, d)
            base = vals[lo:hi]
            if len(base) >= P["c_min_days"]:
                med = statistics.median(base)
                p90 = sorted(base)[min(len(base) - 1, int(.9 * len(base)))]
                if x >= P["c_p90_x"] * p90 and (n >= P["b_weak"] or _rank(a_lv) >= _rank("moderate")):
                    add("C", "moderate", d, ex_entries, "Cad", d + ":p90")
                elif x >= P["c_med_x"] * med:
                    add("C", "weak", d, ex_entries, "Cad", d + ":med")
        # E - ten sam dungeon kilka razy jednego dnia (wbudowany: 1 podejście dziennie)
        seen = {}
        for j in comp:
            seen.setdefault(hist[j].get("dungeon"), []).append(j)
        for dg_id, js in seen.items():
            if len(js) > 1:
                add("E", "weak", d, js, "dg_dubel", f"{d}:{dg_id}")
    # E - wartości ponad rekordy świata, sprzeczna data, seria skrajnych wpisów, powtarzane skrajne wpisy
    for i, why in imp.items():
        for w in sorted(why):
            add("E", "moderate", hist[i].get("date", ""), [i], w, f"{i}:{w}")
    for i, h in enumerate(hist):
        t = _ts(h)
        try:
            dd = date.fromisoformat(str(h.get("date", ""))[:10])
        except ValueError:
            continue
        if t and (dd - t.date()).days > P["e_future_days"]:
            add("E", "weak", h.get("date", ""), [i], "data", f"{i}:data")
    stamped = sorted((t, i) for i in imp if (t := _ts(hist[i])))
    for k in range(len(stamped)):
        win = [i for t, i in stamped[k:k + P["e_burst_n"]] if (t - stamped[k][0]).total_seconds() <= P["e_burst_s"]]
        if len(win) >= P["e_burst_n"]:
            add("E", "moderate", hist[win[0]].get("date", ""), win, "seria", f"burst:{win[0]}")
    same = {}
    for i in imp:
        same.setdefault((hist[i].get("ex"), tuple(_sets(hist[i]))), []).append(i)
    for js in same.values():
        if len({hist[j].get("date") for j in js}) >= P["e_repeat_days"]:
            add("E", "moderate", hist[js[0]].get("date", ""), js, "powtorka", f"rep:{js[0]}")
    # --- łączenie: dzień czerwony = wysokie ryzyko i co najmniej jeden incydent rozstrzygający ---
    per_day = {}
    for x in inc:
        per_day.setdefault(x["day"], []).append(x)
    red_days, red_entries, soft = {}, {}, {}
    for d, xs in per_day.items():
        risk = 1.0
        for x in xs:
            risk *= 1 - x["w"]
        risk = 1 - risk
        if risk >= P["red_risk"] and any(x["solo"] and x["w"] >= LEVELS["moderate"] for x in xs):
            red_days[d] = sorted({x["why"] for x in xs if x["w"] >= LEVELS["weak"]})
            for x in xs:
                for j in x["entries"]:
                    red_entries.setdefault(j, set()).add(x["why"])
    for x in inc:
        if x["sig"] == "E" and x["w"] >= LEVELS["moderate"]:
            for j in x["entries"]:
                if j not in red_entries:
                    soft.setdefault(j, set()).add(x["why"])
    res = dict(v=VERSION, unreliable=bool(red_days), days=red_days, entries={j: sorted(w) for j, w in red_entries.items()},
               soft={j: sorted(w) for j, w in soft.items()}, n_entries=len(red_entries), n_days=len(red_days),
               incidents=[{k: v for k, v in x.items() if k != "entries"} for x in inc])
    _MEMO.update(key=key, res=res)
    return res


def texts(codes):
    return [REASONS.get(c, c) for c in codes]
