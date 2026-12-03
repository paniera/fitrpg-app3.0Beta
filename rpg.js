/* FitRPG 3.0 BETA - zakładka RPG (postać, ekwipunek, wygląd, kolekcja, handlarz; Dungeony jako podstrona).
   Wszystkie wzory, ceny, szanse i statystyki liczy rdzeń w Pythonie (fitrpg_rpg_*.py przez fitrpg_web.py) - tutaj
   tylko wyświetlanie. Grafika low-poly: geometria z fitrpg_rpg_grafika.py, rysowana przez lowPoly() (rysunki.js).
   Warstwa RPG nie wpływa na XP, poziomy, rekordy ani trening. Specyfikacja v3.0, rozdz. 2, 10, 16, 17, 20. */
"use strict";
const RPG = { icons: {}, inv: { cat: "", text: "", slot: "" }, col: { cat: "", text: "", only: false }, mtab: "buy",
              infoShown: false };
const RSLOTS_L = ["helm", "chest", "gloves", "legs", "boots"], RSLOTS_R = ["mainHand", "offHand", "neck", "ring1", "ring2"];
const SLOT_PH = { helm: "armor_M09_helm", chest: "armor_M09_chest", gloves: "armor_M09_gloves", legs: "armor_M09_legs",
                  boots: "armor_M09_boots", mainHand: "weapon_W01", offHand: "offhand_OH02", neck: "jewel_J05",
                  ring1: "jewel_J16", ring2: "jewel_J16" };
const INV_CATS = [["", "Wszystko"], ["weapon", "Broń"], ["armor", "Zbroje"], ["offhand", "Lewa ręka"], ["jewelry", "Biżuteria"],
                  ["material", "Surowce"], ["treasure", "Skarby"], ["special", "Specjalne"]];
/* odmiana: 1 moneta, 2-4 monety (oprócz 12-14), 5+ monet */
const plW = (n, a, b, c) => { n = Math.abs(n | 0); return n === 1 ? a : (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14)) ? b : c; };
const monetW = n => plW(n, "moneta", "monety", "monet");
const monet = n => `${n} ${monetW(n)}`;

/* ---------------- ikony przedmiotów (low-poly, ramka jakości) ---------------- */
function rpgIcons(ids) {
  const miss = [...new Set(ids)].filter(i => i && !RPG.icons[i]);
  if (miss.length) Object.assign(RPG.icons, call("rpg_icons", JSON.stringify(miss)));
}
function itemIcon(def, q, o = {}) {
  const qc = (S.rq || {})[q] || "#9aa1ad";
  return `<span class="qi q${q}${o.gray ? " gray" : ""}${o.ench ? " ench" : ""}${o.cls ? " " + o.cls : ""}" style="--qc:${qc}">
    <svg viewBox="0 0 64 64" aria-hidden="true">${lowPoly(RPG.icons[def] || [])}</svg>
    ${o.nosym ? "" : `<b class="qs">${["", "I", "II", "III", "IV", "V", "VI"][q] || ""}</b>`}
    ${o.lvl ? `<i class="ql">+${o.lvl}</i>` : ""}${o.n > 1 ? `<i class="qn">×${o.n}</i>` : ""}${o.lock ? `<i class="qlock">${ic("lock", 13)}</i>` : ""}</span>`;
}
/* v3.0 Beta 1.0.1: postać i założone wyposażenie bez animacji (statyczny rysunek) */
function charSvg(layers) {
  return `<svg class="char" viewBox="0 0 160 220" aria-label="Postać">${lowPoly(layers.map(l => [l.p, l.c]))}</svg>`;
}

/* ---------------- RPG: wejście, podstrony ---------------- */
function rpgNav() {
  const t = (k, icn, label) => `<button data-rs="${k}" class="${(S.rsub || "char") === k ? "on" : ""}">${ic(icn, 18)}${label}</button>`;
  return `<div class="rnav" id="rnav">${t("char", "rpg", "Postać")}${t("dungeons", "swords", "Dungeony")}${t("merchant", "shop", "Handlarz")}${t("collection", "book", "Kolekcja")}</div>
    <div class="rsoon muted small">${ic("hammer", 14)}Kowal · ${ic("enchant", 14)}Zaklinacz · ${ic("paw", 14)}Pety · ${ic("tree", 14)}Drzewko · ${ic("duel", 14)}Pojedynki - w kolejnych wersjach beta</div>`;
}
/* v3.0 Beta 1.0.1: zakładki RPG obsługuje jeden stały odbiornik kliknięć na całym dokumencie - nie zależy
   od tego, czy podstrona narysowała się bez błędu, i nie da się go „zgubić” przy przerysowaniu ekranu.
   Wcześniej odbiornik był przypinany do paska po każdym narysowaniu podstrony: gdy podstrona przerwała rysowanie
   błędem, pasek zostawał bez obsługi i zakładki przestawały reagować. */
function rpgNavGo(b) {
  if (getRun() && b.dataset.rs !== "dungeons") return toast("Trwa dungeon - dokończ go albo się poddaj.", 3000);
  if (b.dataset.rs === S.rsub && !S.dg) return;
  S.rsub = b.dataset.rs; if (S.rsub !== "dungeons") S.dg = null;
  render(); window.scrollTo(0, 0);
}
document.addEventListener("click", e => {
  const b = e.target.closest && e.target.closest("#rnav [data-rs]");
  if (b && S.tab === "rpg") rpgNavGo(b);
});
function bindRpgNav() { /* zgodność: obsługa jest stała (rpgNavGo) */ }
function renderRPG() {
  try {
    if (!S.rq) S.rq = Object.fromEntries(call("rpg_meta").qualities.map(x => [x.q, x.qcolor]));
    if (!RPG.allIcons) { Object.assign(RPG.icons, call("rpg_icons_all")); RPG.allIcons = true; }   // raz: wszystkie ikony
    const sub = getRun() ? "dungeons" : (S.rsub || "char");
    S.rsub = sub;
    if (sub === "dungeons") { renderDungeons(); main().insertAdjacentHTML("afterbegin", rpgNav()); return; }
    ({ char: renderRpgChar, merchant: renderMerchant, collection: renderCollection })[sub]();
    rpgFirstEntry(sub);
  } catch (e) {                                       // podstrona się nie narysowała - zakładki nadal działają
    console.error("RPG", e);
    main().innerHTML = rpgNav() + `<div class="card small lockwhy">${ic("info", 14)}Nie udało się wyświetlić tej zakładki. Wybierz inną zakładkę albo uruchom aplikację ponownie.<div class="muted small" style="margin-top:4px">${esc(String(e && e.message || e).split("\n").filter(Boolean).pop() || "")}</div></div>`;
  }
}
/* Rozdz. 1.5: przy pierwszym wejściu - informacja o warstwie RPG i cofaniu wpisów (można wyłączyć na stałe),
   krótkie wprowadzenie do pominięcia. Wersja Beta: okienko „Funkcja eksperymentalna” przy każdej nowej podstronie. */
function rpgFirstEntry(sub) {
  const labels = { char: "RPG - postać i ekwipunek", merchant: "Handlarz", collection: "Kolekcja" };
  betaInfo("rpg_" + sub, labels[sub] || "RPG", () => {
    if (sub !== "char" || RPG.infoShown) return;
    const st = RPG.st || call("rpg_state");
    if ((st.flags || {}).infoNever) return;
    RPG.infoShown = true;
    sheet(`<h2>${ic("rpg", 22)}RPG w FitRPG</h2>
      <div class="small">RPG w FitRPG to dodatkowa warstwa gry. Dotychczasowe treningi, XP, poziomy i osiągnięcia pozostają bez zmian. Nowe monety, surowce i przedmioty zdobywasz od teraz.</div>
      <div class="small" style="margin-top:8px">Nagrody RPG otrzymane za trening lub dungeon można cofnąć tylko wtedy, gdy wszystkie nagrodzone przedmioty i surowce nadal posiadasz i nie zostały sprzedane, zużyte, przekształcone ani użyte do ulepszenia. Założenie przedmiotu nie blokuje cofania. Sprzedaż, ulepszenie, zaklęcie lub zużycie nagrody blokuje cofnięcie wpisu, z którego pochodziła.</div>
      <div class="small" style="margin-top:8px"><a href="#" id="rihow">Jak działa cofanie wpisów?</a></div>
      <div class="btns"><button id="rinev">Nie pokazuj ponownie</button><button class="primary" id="riok">Rozumiem</button></div>`, s => {
      const next = () => { closeSheet(); if (!(st.flags || {}).tutorial) rpgTutorial(); };
      $("#riok", s).onclick = next;
      $("#rinev", s).onclick = () => { call("rpg_flag", "infoNever", true); next(); };
      $("#rihow", s).onclick = ev => { ev.preventDefault(); infoSheet("Cofanie wpisów", "Każdy wpis w Historii nadal można cofnąć jak w wersji 2.3.3. Jeżeli wpis dał nagrody RPG, cofnięcie usuwa też te nagrody - dlatego jest możliwe tylko, gdy wszystkie są nienaruszone:\n\n• monety z tej nagrody nie zostały wydane (wydawanie zużywa najpierw najstarsze monety),\n• przedmioty i surowce nie zostały sprzedane ani zużyte.\n\nZałożony przedmiot zostanie przy cofnięciu zdjęty i usunięty. Gdy cofnięcie jest zablokowane, szczegóły wpisu pokazują konkretny powód."); };
    });
  });
}
function rpgTutorial() {
  const steps = [["rpg", "Postać i ekwipunek", "Postać ma 10 miejsc na wyposażenie: zbroję (5 części), broń w prawej i lewej ręce, naszyjnik i dwa pierścienie. Dotknij pustego miejsca, żeby zobaczyć pasujące przedmioty, albo przedmiotu - żeby go założyć, zdjąć lub porównać."],
                 ["coin", "Monety i łup", "Każdy trening daje monety (1 za ok. 12 XP z serii). Zadania dają monety i surowce, a ukończony dungeon - monety, surowce i szansę na wyposażenie, skarb, Uranit lub jajko. Pierwszy dungeon od teraz daje jajko na pewno."],
                 ["shop", "Handlarz i kolekcja", "Handlarz codziennie o północy ma 8 nowych towarów i skupuje wszystko z ekwipunku. Kolekcja pokazuje każdy przedmiot gry w 6 jakościach i 11 poziomach - zdobyte w kolorze, pozostałe w szarości."]];
  let k = 0;
  const show = () => {
    const [icn, t, txt] = steps[k];
    sheet(`<h2>${ic(icn, 22)}${t}</h2><div class="small">${txt}</div><div class="muted small" style="margin-top:6px">${k + 1} / ${steps.length}</div>
      <div class="btns"><button id="tskip">Pomiń</button><button class="primary" id="tnext">${k < steps.length - 1 ? "Dalej" : "Zaczynam"}</button></div>`, s => {
      $("#tskip", s).onclick = () => { call("rpg_flag", "tutorial", true); closeSheet(); };
      $("#tnext", s).onclick = () => { if (++k < steps.length) show(); else { call("rpg_flag", "tutorial", true); closeSheet(); } };
    });
  };
  show();
}

/* ---------------- POSTAĆ: makieta 1-14 ---------------- */
function slotBtn(st, s) {
  const it = st.slots[s];
  if (s === "offHand" && st.lock2h && st.slots.mainHand) {
    const m = st.slots.mainHand;
    return `<button class="rslot lock" data-slot="${s}" title="Zajęte przez broń dwuręczną">${itemIcon(m.def_id, m.q, { gray: true, nosym: true, lock: true })}<span>Zajęte przez broń dwuręczną</span></button>`;
  }
  if (it) return `<button class="rslot" data-slot="${s}">${itemIcon(it.def_id, it.q, { lvl: it.lvl, ench: it.ench })}<span>${esc(st.slot_names[s])}</span></button>`;
  return `<button class="rslot empty" data-slot="${s}">${itemIcon(SLOT_PH[s], 1, { gray: true, nosym: true, cls: "ph" })}<span>${esc(st.slot_names[s])}</span></button>`;
}
function renderRpgChar() {
  const st = RPG.st = call("rpg_state");
  rpgIcons([...Object.values(SLOT_PH), ...st.inventory.map(e => e.def_id)]);
  const f = RPG.inv;
  main().innerHTML = rpgNav() + `
  <div class="rtop"><span class="coins">${ic("coin", 20)}<b>${st.coins}</b> ${monetW(st.coins)}</span><span class="cp">Moc bojowa <b>${st.cp}</b></span></div>
  ${st.conflicts && st.conflicts.length ? `<div class="card small lockwhy">${ic("lock", 14)}Po połączeniu danych z drugim telefonem: ${esc(st.conflicts.map(c => c.text || ("nagroda wpisu nie mogła zostać cofnięta - " + c.why)).join("; "))}.</div>` : ""}
  <div class="rchar">
    <div class="rslots">${RSLOTS_L.map(s => slotBtn(st, s)).join("")}</div>
    <div class="rprev"><button class="rcust" id="rcust" aria-label="Wygląd postaci" title="Wygląd postaci">${ic("brush", 20)}</button>${charSvg(st.character)}</div>
    <div class="rslots">${RSLOTS_R.map(s => slotBtn(st, s)).join("")}</div>
  </div>
  <div class="card"><h3>STATYSTYKI BOJOWE</h3>
    <div class="muted small">Tylko do walki w RPG - nie wpływają na XP ani na trening.</div>
    <div class="rstats">${st.stats.map(r => `<div class="row small"><span class="grow">${esc(r.label)}</span><b>${esc(r.value)}</b><button class="ghost icbtn rinfo" data-k="${r.key}" data-l="${esc(r.label)}" aria-label="Jak to liczone?">${ic("info", 15)}</button></div>`).join("")}</div>
    ${st.effects.length ? `<div class="small gold" style="margin-top:6px">${st.effects.map(x => `${esc(x.name)} (${esc(x.set)}): ${esc(x.text)}`).join("<br>")}</div>` : ""}
    <div class="btns"><button id="rsrc">Skąd pochodzą statystyki?</button></div></div>
  <div class="card" id="rinv"><h3>EKWIPUNEK</h3>
    <input id="riq" type="search" placeholder="Szukaj w ekwipunku…" value="${esc(f.text)}">
    <div class="chips">${INV_CATS.map(([k, l]) => `<button class="chip ${f.cat === k && !f.slot ? "on" : ""}" data-ic2="${k}">${l}</button>`).join("")}
      ${f.slot ? `<button class="chip on" id="rislot">${ic("close", 12)}${esc(st.slot_names[f.slot])}</button>` : ""}</div>
    <div class="rgrid" id="rig"></div></div>`;
  const fill = () => {
    const ws = words(f.text);
    const items = st.inventory.filter(e => (!f.slot ? (!f.cat || e.cat === f.cat) : (e.fits || []).includes(f.slot)) && ws.every(w => norm(e.name).includes(w)));
    $("#rig").innerHTML = items.map(e => `<button class="rcell${e.equipped ? " eq" : ""}" data-key="${esc(e.key)}">${itemIcon(e.def_id, e.q, { lvl: e.lvl, ench: e.ench, n: e.n })}
      <span class="nm">${esc(e.name)}</span>${e.egg ? `<span class="pbar thin"><i style="width:${Math.min(100, 100 * e.egg.progress / e.egg.target)}%"></i></span>` : ""}${e.equipped ? `<span class="eqm">założone</span>` : ""}</button>`).join("")
      || `<div class="muted small" style="padding:8px">${f.slot ? "Nie masz jeszcze przedmiotu do tego miejsca. Zdobywaj łup w dungeonach albo kup go u handlarza." : "Brak przedmiotów. Monety dostajesz za każdy trening, a przedmioty i surowce - za zadania i dungeony."}</div>`;
  };
  fill();
  $("#riq").oninput = e => { f.text = e.target.value; fill(); };
  main().onclick = e => {
    const c = e.target.closest("[data-ic2]");
    if (c) { f.cat = c.dataset.ic2; f.slot = ""; return renderRpgChar(); }
    if (e.target.closest("#rislot")) { f.slot = ""; return renderRpgChar(); }
    const sl = e.target.closest("[data-slot]");
    if (sl) {
      const s = sl.dataset.slot, it = st.slots[s];
      if (s === "offHand" && st.lock2h) return infoSheet("Lewa ręka", "Zajęte przez broń dwuręczną. Zdejmij broń dwuręczną z prawej ręki, aby założyć tarczę, katalizator albo drugą broń jednoręczną.");
      if (it) return itemSheet(it.key);
      f.slot = s; f.cat = ""; renderRpgChar(); $("#rinv").scrollIntoView({ behavior: "smooth", block: "start" }); return;
    }
    const k = e.target.closest("[data-key]");
    if (k) return itemSheet(k.dataset.key, f.slot);
    const inf = e.target.closest(".rinfo");
    if (inf) return infoSheet(inf.dataset.l, call("rpg_stat_info", inf.dataset.k).text);
  };
  $("#rsrc").onclick = sourcesSheet;
  $("#rcust").onclick = customSheet;
}
function itemSheet(key, wantSlot = "") {
  const x = call("rpg_item", key);
  if (!x.ok) return toast(x.error, 3500);
  rpgIcons([x.def_id]);
  const lines = (x.lines || []).map(l => `<div class="small ${l.t === "base" ? "" : l.neg ? "neg" : "pos"}">${l.t === "enchant" ? ic("sparkle", 12) : ""}${esc(l.text)}</div>`).join("");
  const set = x.set ? `<div class="card rset"><b>${esc(x.set.name)}</b> <span class="muted small">(zbroja ${esc(x.set.arch.toLowerCase())}, założone ${x.set.have}/5)</span>
      ${x.set.tiers.map(t => `<div class="small ${t.on ? "pos" : "muted"}">${t.n}/5: ${esc(t.text)}</div>`).join("")}
      ${x.set.flaw ? `<div class="small ${x.set.flaw_on ? "neg" : "muted"}">Wada (od 2/5): ${esc(x.set.flaw)}</div>` : ""}</div>` : "";
  const cmp = x.compare && x.compare.length ? `<div class="card"><b class="small">Po założeniu (${esc(x.compare_slot)}):</b>
      ${x.compare.map(r => `<div class="row small"><span class="grow">${esc(r.label)}</span><b class="${r.good ? "pos" : "neg"}">${esc(r.text)}</b></div>`).join("")}</div>` : "";
  const egg = x.egg ? `<div class="card small">Cel wyklucia: <b>${esc(x.egg.goal)}</b> · postęp ${x.egg.progress} / ${x.egg.target}
      <div class="pbar"><i style="width:${Math.min(100, 100 * x.egg.progress / x.egg.target)}%"></i></div>
      <div class="muted">Liczą się tylko treningi po zdobyciu jajka. Wyklucie peta - w kolejnej wersji beta.</div></div>` : "";
  let acts = "";
  if (x.kind === "item" && x.equipable) {
    if (x.equipped) acts += `<button id="iun">Zdejmij</button>`;
    else if (x.slots.length > 1) acts += x.slots.map(s => `<button class="primary" data-eq="${s}">${s === "offHand" ? "Do lewej ręki" : s === "mainHand" ? "Do prawej ręki" : "Załóż: " + esc(x.slot_names[s])}</button>`).join("");
    else acts += `<button class="primary" data-eq="${x.slots[0]}">Załóż</button>`;
  }
  sheet(`<div class="ihead">${itemIcon(x.def_id, x.q, { lvl: x.lvl, cls: "big" })}<div class="grow">
      <h2 style="color:${x.qcolor}">${esc(x.name)}${x.kind === "stack" && x.n > 1 ? ` <span class="muted">×${x.n}</span>` : ""}</h2>
      <div class="small"><b style="color:${x.qcolor}">${x.qsym} · ${esc(x.qname)}</b>${x.kind === "item" && x.equipable ? ` · poziom ${x.lvl}/10` : ""}${x.equipped ? ` · <span class="pos">założone</span>` : ""}</div>
      <div class="muted small">${esc(x.head)}</div></div></div>
    ${lines ? `<div class="card">${lines}</div>` : ""}${set}${cmp}${egg}
    <div class="lore small">${esc(x.desc)}</div>
    <div class="muted small">Wartość u handlarza: ${monet(x.value)}${x.kind === "stack" ? " za sztukę" : ""}${x.origin ? ` · pochodzenie: ${esc(x.origin)}` : ""}</div>
    ${acts ? `<div class="btns">${acts}</div>` : ""}
    <div class="btns">${x.equipable ? `<button disabled title="w kolejnej becie">${ic("hammer", 15)}Ulepsz</button><button disabled title="w kolejnej becie">${ic("enchant", 15)}Zaklnij</button>` : ""}<button id="icol">${ic("book", 15)}Pokaż w kolekcji</button></div>
    ${x.equipable ? `<div class="muted small">Kowal (ulepszanie) i zaklinacz pojawią się w kolejnych wersjach beta.</div>` : ""}
    <div class="btns"><button id="ix">Zamknij</button></div>`, s => {
    $("#ix", s).onclick = closeSheet;
    s.querySelectorAll("[data-eq]").forEach(b => (b.onclick = () => {
      const r = call("rpg_equip", key, b.dataset.eq);
      if (!r.ok) return toast(r.error, 4000);
      FX.play("equip"); FX.vibrate(20); closeSheet(); RPG.inv.slot = ""; render();
    }));
    if ($("#iun", s)) $("#iun", s).onclick = () => { call("rpg_unequip", x.equipped); FX.play("equip"); closeSheet(); render(); };
    $("#icol", s).onclick = () => { closeSheet(); S.rsub = "collection"; render(); defSheet(x.def_id, x.q, x.lvl || 0); };
  });
}
function sourcesSheet() {
  const r = call("rpg_sources");
  sheet(`<h2>Skąd pochodzą statystyki?</h2><div class="muted small">${esc(r.base)}</div>
    ${r.sources.map(x => `<div class="card"><b class="small">${esc(x.src)}: ${esc(x.name)}</b>${x.stats.map(t => `<div class="small">${esc(t)}</div>`).join("")}</div>`).join("") || `<div class="muted small" style="margin:8px 0">Nic nie jest założone.</div>`}
    ${r.specials.length ? `<div class="card"><b class="small">Efekty specjalne (pojedynki - kolejne bety)</b>${r.specials.map(t => `<div class="small">${esc(t)}</div>`).join("")}</div>` : ""}
    ${r.capped.length ? `<div class="card"><b class="small">Ograniczone limitem</b>${r.capped.map(t => `<div class="small neg">${esc(t)}</div>`).join("")}</div>` : ""}
    <div class="btns"><button id="sx">Zamknij</button></div>`, s => ($("#sx", s).onclick = closeSheet));
}
/* Element 11 makiety: wygląd postaci (bez wpływu na statystyki) - podgląd na żywo, zapis jednym przyciskiem. */
function customSheet() {
  const o = call("rpg_cosmetic_options"), cur = Object.assign({}, RPG.st.cosmetics);
  const sw = (k, list) => `<div class="swatches" data-k="${k}">${list.map((c, i) => `<button class="sw ${cur[k] === i ? "on" : ""}" data-v="${i}" style="background:${c}" aria-label="${k} ${i + 1}"></button>`).join("")}</div>`;
  const chips = (k, list) => `<div class="chips" data-k="${k}">${list.map((t, i) => `<button class="chip ${cur[k] === i ? "on" : ""}" data-v="${i}">${esc(t)}</button>`).join("")}</div>`;
  sheet(`<h2>${ic("brush", 22)}Wygląd postaci</h2><div class="muted small">Wygląd nie zmienia statystyk ani danych treningowych.</div>
    <div class="rprev small-prev" id="cprev">${charSvg(call("rpg_preview", JSON.stringify(cur)))}</div>
    <div class="small"><b>Skóra</b></div>${sw("skin", o.skin)}
    <div class="small"><b>Kolor włosów</b></div>${sw("hairColor", o.hairColor)}
    <div class="small"><b>Fryzura</b></div>${chips("hair", o.hair)}
    <div class="small"><b>Ubranie</b></div>${chips("outfit", o.outfit)}
    <div class="small"><b>Akcent</b></div>${sw("accent", o.accent)}
    <div class="btns"><button id="cx">Anuluj</button><button class="primary" id="cok">Zapisz wygląd</button></div>`, s => {
    s.onclick = e => {
      const b = e.target.closest("[data-v]"); if (!b) return;
      const k = b.parentElement.dataset.k; cur[k] = +b.dataset.v;
      b.parentElement.querySelectorAll("[data-v]").forEach(x => x.classList.toggle("on", x === b));
      $("#cprev", s).innerHTML = charSvg(call("rpg_preview", JSON.stringify(cur)));
    };
    $("#cx", s).onclick = closeSheet;
    $("#cok", s).onclick = () => { call("rpg_cosmetic", JSON.stringify(cur)); closeSheet(); toast("Wygląd zapisany."); render(); };
  });
}

/* ---------------- KOLEKCJA (rozdz. 17) - siatka z wirtualizacją: w DOM tylko widoczne wiersze ---------------- */
function renderCollection() {
  const c = call("rpg_collection"), f = RPG.col, sm = c.summary;
  main().innerHTML = rpgNav() + `<div class="card">
    <div class="row"><b class="grow">Odkryto ${sm.defs_found} z ${sm.defs} przedmiotów</b><b class="gold">${sm.pct}%</b></div>
    <div class="muted small">Jakości: ${sm.q_found} z ${sm.q} · przedmiot w kolorze = zdobyty w danej jakości, w szarości - jeszcze nie</div>
    ${sm.cats.map(x => `<div class="row small" style="margin-top:4px"><span class="grow">${esc(x.name)}</span><span class="muted">${x.q_found}/${x.q}</span></div><div class="pbar thin"><i style="width:${x.q ? 100 * x.q_found / x.q : 0}%"></i></div>`).join("")}
    <input id="cq" type="search" placeholder="Szukaj w kolekcji…" value="${esc(f.text)}" style="margin-top:8px">
    <div class="chips">${INV_CATS.map(([k, l]) => `<button class="chip ${f.cat === k ? "on" : ""}" data-cc="${k}">${l}</button>`).join("")}
      <button class="chip ${f.only ? "on" : ""}" id="conly">Tylko odkryte</button></div></div>
    <div class="vgrid" id="cgrid"><div class="vin" id="cin"></div></div>`;
  let items = [], last = "", raf = 0;
  /* v3.0 Beta 1.0.1: wirtualizacja względem przewijania całej strony (bez osobnego pola przewijania) - w DOM są tylko
     wiersze widoczne na ekranie (+ zapas), rysowanie najwyżej raz na klatkę */
  const COLW = 96, ROWH = 136, box = $("#cgrid"), inner = $("#cin");
  const filt = () => {
    const ws = words(f.text);
    items = c.items.filter(x => (!f.cat || x.cat === f.cat) && (!f.only || x.found.length) && ws.every(w => norm(x.name).includes(w)));
    last = ""; draw();
  };
  const draw = () => {
    raf = 0;
    if (!document.body.contains(box)) { window.removeEventListener("scroll", onScroll); window.removeEventListener("resize", onScroll); return; }
    const cols = Math.max(3, Math.floor(box.clientWidth / COLW)), rows = Math.ceil(items.length / cols);
    inner.style.height = Math.max(rows * ROWH, 60) + "px";
    const top = -box.getBoundingClientRect().top;
    const r0 = Math.max(0, Math.floor(top / ROWH) - 2), r1 = Math.min(rows, Math.ceil((top + window.innerHeight) / ROWH) + 2);
    const key = [cols, r0, r1, items.length].join("/");
    if (key === last) return;
    last = key;
    const vis = items.slice(r0 * cols, r1 * cols);
    rpgIcons(vis.map(x => x.id));
    if (!items.length) { inner.innerHTML = `<div class="muted small" style="padding:14px">Brak przedmiotów dla tych filtrów.</div>`; return; }
    inner.innerHTML = vis.map((x, k) => {
      const i = r0 * cols + k, top = Math.floor(i / cols) * ROWH, left = (i % cols) * (100 / cols);
      const best = x.found.length ? Math.max(...x.found) : x.qs[0];
      return `<button class="ccell" data-def="${x.id}" style="top:${top}px;left:${left}%;width:${100 / cols}%">${itemIcon(x.id, best, { gray: !x.found.length, nosym: true })}
        <span class="nm">${esc(x.name)}</span><span class="qdots">${x.qs.map(q => `<i class="${x.found.includes(q) ? "on" : ""}" style="--qc:${S.rq[q]}"></i>`).join("")}</span></button>`;
    }).join("");
  };
  function onScroll() {                               // najwyżej raz na klatkę; zapasowo po 120 ms (gdy klatki stoją)
    if (raf) return;
    raf = 1;
    const go = () => { if (raf) draw(); };
    requestAnimationFrame(go); setTimeout(go, 120);
  }
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("resize", onScroll, { passive: true });
  $("#cq").oninput = e => { f.text = e.target.value; filt(); };
  main().onclick = e => {
    const cc = e.target.closest("[data-cc]");
    if (cc) { f.cat = cc.dataset.cc; return renderCollection(); }
    if (e.target.closest("#conly")) { f.only = !f.only; return renderCollection(); }
    const d = e.target.closest("[data-def]");
    if (d) defSheet(d.dataset.def, null, 0);
  };
  filt();
}
/* Karta w kolekcji: dowolny z 66 stanów (jakość x poziom) bez posiadania przedmiotu - wartości liczy rdzeń. */
function defSheet(id, q, lvl) {
  const x = call("rpg_def", id, q || 0, lvl || 0);
  rpgIcons([id]);
  const gray = !x.found.includes(x.q);
  sheet(`<div class="ihead">${itemIcon(id, x.q, { gray, lvl: x.lvl, cls: "big" })}<div class="grow"><h2 style="color:${x.qcolor}">${esc(x.name)}</h2>
      <div class="small"><b style="color:${x.qcolor}">${x.qsym} · ${esc(x.qname)}</b>${x.equip ? ` · poziom ${x.lvl}/10 · mnożnik ×${x.m}` : ""}</div>
      <div class="muted small">${esc(x.head)}${gray ? " · jeszcze nie zdobyty w tej jakości" : ""}</div></div></div>
    <div class="chips">${x.qualities.map(qq => `<button class="chip ${qq === x.q ? "on" : ""}" data-q="${qq}" style="--qc:${S.rq[qq]}"><i class="qdot" style="background:${S.rq[qq]}"></i>${["", "I", "II", "III", "IV", "V", "VI"][qq]}</button>`).join("")}</div>
    ${x.equip ? `<div class="setrow"><div class="row"><span class="grow">Poziom</span><b id="dl">${x.lvl}</b></div><input type="range" id="dlv" min="0" max="10" step="1" value="${x.lvl}" style="--v:${x.lvl * 10}%"></div>` : ""}
    ${x.lines ? `<div class="card">${x.lines.map(l => `<div class="small ${l.t === "base" ? "" : l.neg ? "neg" : "pos"}">${esc(l.text)}</div>`).join("")}</div>` : ""}
    ${x.set ? `<div class="card rset"><b>${esc(x.set.name)}</b> <span class="muted small">(zbroja ${esc(x.set.arch.toLowerCase())})</span>${x.set.tiers.map(t => `<div class="small">${t.n}/5: ${esc(t.text)}</div>`).join("")}${x.set.flaw ? `<div class="small neg">Wada (od 2/5): ${esc(x.set.flaw)}</div>` : ""}<div class="muted small">Części: ${esc(x.set.pieces.join(", "))}</div></div>` : ""}
    <div class="lore small">${esc(x.desc)}</div>
    <div class="muted small">Wartość u handlarza: ${monet(x.value)}${x.equip ? "" : " za sztukę"}</div>
    ${x.upgrade ? `<details class="card"><summary class="small"><b>${esc(x.upgrade.kind)}</b> - koszt u kowala (kowal w kolejnej becie)</summary><div class="small">${esc(x.upgrade.mats.join(", "))} · ${monet(x.upgrade.coins)}</div><div class="muted small">Receptura: ${esc(x.recipe.join(", "))}</div></details>` : ""}
    ${x.pool && x.pool.length ? `<details class="card"><summary class="small"><b>Możliwe zaklęcia</b> (zakresy dla tej jakości)</summary>${x.pool.map(t => `<div class="small">${esc(t)}</div>`).join("")}</details>` : ""}
    <div class="btns"><button id="dx">Zamknij</button></div>`, s => {
    $("#dx", s).onclick = closeSheet;
    s.querySelectorAll("[data-q]").forEach(b => (b.onclick = () => defSheet(id, +b.dataset.q, x.lvl || 0)));
    const r = $("#dlv", s);
    if (r) { r.oninput = () => { $("#dl", s).textContent = r.value; r.style.setProperty("--v", r.value * 10 + "%"); }; r.onchange = () => defSheet(id, x.q, +r.value); }
  });
}

/* ---------------- HANDLARZ (rozdz. 10.6-10.7) ---------------- */
function renderMerchant() {
  const m = call("rpg_merchant");
  rpgIcons([...m.offers.map(o => o.def_id), ...m.inventory.map(e => e.def_id)]);
  const buy = RPG.mtab === "buy";
  main().innerHTML = rpgNav() + `
  <div class="rtop"><span class="coins">${ic("coin", 20)}<b>${m.coins}</b> ${monetW(m.coins)}</span><span class="muted small">nowe towary za ${esc(m.reset)}</span></div>
  <div class="seg"><button data-mt="buy" class="${buy ? "on" : ""}">Kup</button><button data-mt="sell" class="${buy ? "" : "on"}">Sprzedaj</button></div>
  ${buy ? `<div class="rgrid offers">${m.offers.map(o => `<button class="rcell offer${o.bought ? " sold" : ""}" data-of="${o.id}">${itemIcon(o.def_id, o.q, { n: o.n })}
      <span class="nm">${esc(o.name)}</span><span class="price${o.can || o.bought ? "" : " neg"}">${o.bought ? "kupione" : `${ic("coin", 13)}${o.price}`}</span></button>`).join("")}</div>
    <div class="muted small" style="padding:6px">Towary zmieniają się codziennie o północy. Cena zakupu to 3-5 razy wartość sprzedaży.</div>`
  : `<div class="list">${m.inventory.map(e => `<div class="item tap" data-se="${esc(e.key)}">${itemIcon(e.def_id, e.q, { n: e.n, lvl: e.lvl })}
      <div class="nm"><b>${esc(e.name)}</b><span class="muted small">${esc(e.qname)}${e.n > 1 ? ` · ×${e.n}` : ""}${e.equipped ? " · założone" : ""}</span></div>
      <b class="gold" style="flex:none">${e.value}${e.n > 1 ? "/szt." : ""}</b></div>`).join("") || `<div class="item muted">Nie masz nic do sprzedania.</div>`}</div>
    <div class="muted small" style="padding:6px">Sprzedaż przedmiotu albo surowca z nagrody blokuje cofnięcie wpisu, z którego pochodzi.</div>`}`;
  main().onclick = e => {
    const t = e.target.closest("[data-mt]");
    if (t) { RPG.mtab = t.dataset.mt; return renderMerchant(); }
    const of = e.target.closest("[data-of]");
    if (of) {
      const o = m.offers.find(x => x.id === of.dataset.of);
      if (o.bought) return toast("Ten towar został już kupiony.");
      if (!o.can) return toast(`Brakuje monet: masz ${m.coins}, potrzeba ${o.price}.`, 3500);
      return confirmSheet("Kupić?", `${o.name}${o.n > 1 ? " ×" + o.n : ""} (${o.qname})\nCena: ${monet(o.price)}\nPo zakupie zostanie: ${monet(m.coins - o.price)}`, "Kup", () => {
        const r = call("rpg_buy", o.id);
        if (!r.ok) return toast(r.error, 4000);
        FX.play("coin"); FX.vibrate(20); toast(r.text, 3000); renderMerchant();
      }, false);
    }
    const se = e.target.closest("[data-se]");
    if (se) sellSheet(m.inventory.find(x => x.key === se.dataset.se));
  };
}
function sellSheet(e) {
  const special = e.cat === "special" || e.def_id === "mat_URANIT";
  const max = e.n || 1;
  sheet(`<div class="ihead">${itemIcon(e.def_id, e.q, { n: e.n, lvl: e.lvl, cls: "big" })}<div class="grow"><h2 style="color:${e.qcolor}">${esc(e.name)}</h2><div class="small">${esc(e.qname)}${max > 1 ? ` · masz ${max} szt.` : ""}</div></div></div>
    ${max > 1 ? `<div class="setrow"><div class="row"><span class="grow">Ile sprzedać</span><b id="sn">${max}</b></div><input type="range" id="snr" min="1" max="${max}" value="${max}" style="--v:100%"></div>` : ""}
    <div class="card"><div class="row"><span class="grow">Otrzymasz</span><b class="gold" id="stot">${monet(e.value * max)}</b></div></div>
    ${special ? `<div class="small lockwhy">${ic("lock", 14)}Uwaga: sprzedajesz ${esc(e.name)} (${max > 1 ? "wybrana liczba sztuk" : "1 szt."}). ${e.def_id === "special_EGG" ? "Sprzedane jajko nie wykluje peta." : e.def_id === "mat_URANIT" ? "Uranit będzie potrzebny kowalowi do podnoszenia jakości." : "Esencje i zwoje będą potrzebne zaklinaczowi."}</div>` : ""}
    <div class="muted small">Sprzedaż blokuje cofnięcie wpisu, z którego pochodzi ta nagroda.</div>
    <div class="btns"><button id="s0">Anuluj</button><button class="primary" id="s1">${e.equipped ? "Zdejmij i sprzedaj" : "Sprzedaj"}</button></div>`, s => {
    const r = $("#snr", s);
    const n = () => (r ? +r.value : 1);
    if (r) r.oninput = () => { $("#sn", s).textContent = r.value; $("#stot", s).textContent = monet(e.value * n()); r.style.setProperty("--v", (100 * (n() - 1) / Math.max(1, max - 1)) + "%"); };
    $("#s0", s).onclick = closeSheet;
    $("#s1", s).onclick = () => {
      const res = call("rpg_sell", e.key, n(), !!e.equipped);
      if (!res.ok) return toast(res.error, 4000);
      FX.play("coin"); FX.vibrate(20); closeSheet(); toast(res.text); renderMerchant();
    };
  });
}
