/* FitRPG 3.0 BETA - service worker: działanie bez internetu i aktualizacje.
   v3.0 Beta: osobne pamięci z prefiksem "fitrpg-v3beta-" i zakres tylko folderu bety. Beta działa pod tym samym adresem
   co stabilna 2.3.3 (paniera.github.io), która ma swoje pamięci "fitrpg-mobile-…" i "fitrpg-pyodide-…" - beta ich nie
   dotyka (czyści wyłącznie swoje stare wersje).
   Uwaga: service worker 2.3.3 przy swojej aktualizacji usuwa wszystkie cudze pamięci, także bety. Dlatego aplikacja
   przy starcie prosi o sprawdzenie pamięci ("sprawdz") - brakujące pliki są pobierane od nowa, gdy jest internet.
   Pliki aplikacji: pamięć wersji (VERSION podmieniane przez zbuduj_mobile.py - nowa wersja = nowa pamięć).
   Silnik Pyodide z CDN: osobna, trwała pamięć (pobierany raz). */
const VERSION = "fitrpg-v3beta-shell-a6048113";
const PREFIX = "fitrpg-v3beta-";
const PYODIDE_CACHE = "fitrpg-v3beta-pyodide-0.26.4";
const SHELL = ["./", "index.html", "style.css", "efekty.js", "rysunki.js", "rpg.js", "app.js", "fitrpg_core.py", "fitrpg_sync.py", "fitrpg_web.py",
               "fitrpg_qrkod.py", "fitrpg_przekaz.py", "fitrpg_rpg_balans.py", "fitrpg_rpg_katalog.py", "fitrpg_rpg_items.py",
               "fitrpg_rpg_grafika.py", "fitrpg_rpg_storage.py", "fitrpg_rpg_economy.py", "fitrpg_rpg_blacksmith.py", "fitrpg_rpg_enchanting.py",
               "fitrpg_rpg_chests.py", "fitrpg_rpg_dev.py", "fitrpg_rpg_dungeons.py", "fitrpg_rpg_pets.py", "fitrpg_rpg_skills.py", "fitrpg_rpg_duel.py", "fitrpg_rpg_builds.py", "fitrpg_rpg_style.py", "fitrpg_rpg_craft.py", "fitrpg_rzetelnosc.py", "jsqr.js", "jsqr_LICENSE.txt",
               "manifest.json", "icon-192.png", "icon-512.png", "icon-maskable-512.png"];   // strona płaska (bez podfolderów)

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.26.4/full/";
const PYODIDE_CORE = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"];

/* Każdy plik osobno: brak jednego pliku na serwerze (np. źle wgrana ikona) nie może zablokować zapisania reszty -
   inaczej aplikacja w ogóle nie działałaby bez internetu. Brakujące pliki są pobierane z sieci przy użyciu. */
function fillShell() {
  return caches.open(VERSION).then(c => Promise.all(SHELL.map(u =>
    fetch(new Request(u, { cache: "reload" })).then(r => (r.ok ? c.put(u, r) : null)).catch(() => null))));
}
function fillEngine() {
  return caches.open(PYODIDE_CACHE).then(async c => {
    for (const f of PYODIDE_CORE) {
      try { if (!(await c.match(PYODIDE_URL + f))) await c.add(PYODIDE_URL + f); } catch (err) { /* bez internetu: dociągnie się przy użyciu */ }
    }
  });
}

self.addEventListener("install", e => { e.waitUntil(Promise.all([fillShell(), fillEngine()])); });

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith(PREFIX) && k !== VERSION && k !== PYODIDE_CACHE)
    .map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

self.addEventListener("message", e => {
  if (e.data === "skipWaiting") self.skipWaiting();
  if (e.data === "sprawdz") {                      // pamięć skasowana z zewnątrz (np. przez 2.3.3) - uzupełnij
    e.waitUntil(caches.has(VERSION).then(ok => (ok ? null : fillShell())).catch(() => null).then(fillEngine));
  }
});

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.hostname === "cdn.jsdelivr.net" && url.pathname.startsWith("/pyodide/")) {
    e.respondWith(caches.open(PYODIDE_CACHE).then(async c => {
      const hit = await c.match(req);
      if (hit) return hit;
      const res = await fetch(req);
      if (res.ok) c.put(req, res.clone());
      return res;
    }));
    return;
  }
  if (url.origin !== self.location.origin) return;
  const scope = new URL(self.registration.scope).pathname;
  if (!url.pathname.startsWith(scope)) return;   // tylko pliki bety (folder), nigdy strony 2.3.3
  e.respondWith(caches.open(VERSION).then(async c => {
    const hit = await c.match(req, { ignoreSearch: true }) ||
      (req.mode === "navigate" ? await c.match("index.html") : null);
    if (hit) return hit;
    return fetch(req);
  }));
});
