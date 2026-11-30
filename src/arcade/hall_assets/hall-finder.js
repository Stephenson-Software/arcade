"use strict";
/* "Find a game": the hall's search box, its "Continue playing" row and its
   "Surprise me", the three ways into a game the list page (landing.py) has.
   Picking one takes the visitor to that cabinet (hall.js __hall.go): a short
   fade and they stand in front of it, as /hall/?at=<slug> starts them.

   The pure part runs under node too (tests/browser/hall_finder_test.cjs):

     HallFinder.match(cabinets, q)        -> the cabinets whose search text has every word of q,
                                             in the list's order (by title), as the list page's
                                             search box finds them (filters.search_text, words ANDed)
     HallFinder.recent(cabinets, slugs)   -> the deployed cabinets named in slugs, in that order
     HallFinder.readRecent(storage)       -> the list's "arcade.recent" slugs (never throws)
     HallFinder.surprise(pool, rnd, avoid)-> one deployed cabinet of pool, not `avoid` when there
                                             is any other; null for none

   Opened by the bar's Find button, F or / on a keyboard, Y on a controller.
   In it: type to narrow, the arrow keys (or the d-pad) move, Enter (or A)
   goes, Esc (or B) closes. */
(function (root) {
  const RECENT_KEY = "arcade.recent";

  const title = (c) => String(c.title || c.slug || "");
  const byTitle = (a, b) => title(a).toLowerCase().localeCompare(title(b).toLowerCase()) || String(a.slug).localeCompare(String(b.slug));

  function words(q) { return String(q || "").toLowerCase().split(/\s+/).filter(Boolean); }

  function match(cabinets, q) {
    const ws = words(q);
    return (cabinets || []).filter((c) => {
      const text = String(c.search || `${c.title || ""} ${c.slug || ""}`).toLowerCase();
      return ws.every((w) => text.indexOf(w) >= 0);
    }).sort(byTitle);
  }

  function recent(cabinets, slugs) {
    const by = new Map((cabinets || []).map((c) => [c.slug, c]));
    const out = [];
    for (const s of slugs || []) {
      const c = by.get(s);
      if (c && c.deployed && out.indexOf(c) < 0) out.push(c);
    }
    return out;
  }

  function readRecent(storage) {
    try {
      const list = JSON.parse((storage && storage.getItem(RECENT_KEY)) || "[]");
      return Array.isArray(list) ? list.filter((s) => typeof s === "string") : [];
    } catch (e) { return []; }
  }

  function surprise(pool, rnd, avoid) {
    let live = (pool || []).filter((c) => c.deployed);
    if (live.length > 1 && avoid) live = live.filter((c) => c.slug !== avoid);
    if (!live.length) return null;
    const r = typeof rnd === "function" ? rnd() : Math.random();
    return live[Math.min(live.length - 1, Math.floor(r * live.length))];
  }

  const HallFinder = {match, recent, readRecent, surprise, RECENT_KEY};
  if (typeof module !== "undefined" && module.exports) { module.exports = HallFinder; return; }
  root.HallFinder = HallFinder;

  /* ------------------------------------------------------------ the panel */
  const $ = (id) => document.getElementById(id);
  const panel = $("finder"), input = $("finder-q"), list = $("finder-list"), button = $("find-btn");
  if (!panel || !input || !list || !button) return;
  const store = (() => { try { return window.localStorage; } catch (e) { return null; } })();
  const state = {open: false, shown: [], at: -1, went: null};
  let opener = null;

  const hall = () => window.__hall;
  const cabinets = () => (hall() && hall().layout ? hall().layout.cabinets : []);
  // A filtered hall (?tag=halloween) offers its lit cabinets first, as its list would.
  function lit(c) {
    const f = hall() && hall().filter;
    return !f || f.lit.indexOf(c.slug) >= 0;
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (ch) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[ch]));

  function row(c, i) {
    const meta = [c.author ? `by ${c.author}` : "", c.deployed ? `${c.plays || 0} plays` : "Coming soon"].filter(Boolean).join(" · ");
    return `<li role="none"><button type="button" role="option" id="finder-o${i}" data-slug="${esc(c.slug)}"`
      + ` aria-selected="false"${c.deployed ? "" : ' class="soon"'}>`
      + `<span class="sw" style="background:rgb(${(c.colour || [0.5, 0.5, 0.5]).map((v) => Math.round(v * 255)).join(",")})"></span>`
      + `<span class="t">${esc(title(c))}${c.new ? ' <span class="badge">New</span>' : ""}</span>`
      + `<span class="m">${esc(meta)}</span></button></li>`;
  }

  function render() {
    const q = input.value;
    const all = cabinets();
    let html = "", shown = [];
    if (!words(q).length) {
      const back = recent(all, readRecent(store));
      if (back.length) {
        html += '<li role="presentation" class="h">Continue playing</li>';
        back.forEach((c) => { html += row(c, shown.length); shown.push(c); });
      }
      html += `<li role="presentation" class="h">${hall() && hall().filter ? "In this hall" : "Every game"}</li>`;
    }
    const found = match(all, q);
    const ordered = found.filter(lit).concat(found.filter((c) => !lit(c)));
    ordered.forEach((c) => { html += row(c, shown.length); shown.push(c); });
    if (!found.length) html += `<li role="presentation" class="none">No game matches “${esc(q.trim())}”.</li>`;
    list.innerHTML = html;
    state.shown = shown;
    $("finder-count").textContent = words(q).length ? `${found.length} found` : `${all.length} games`;
    select(shown.length ? 0 : -1, false);
  }

  function select(i, scroll = true) {
    const prev = list.querySelector('[aria-selected="true"]');
    if (prev) prev.setAttribute("aria-selected", "false");
    state.at = i;
    const el = i >= 0 ? $(`finder-o${i}`) : null;
    if (el) {
      el.setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", el.id);
      if (scroll) el.scrollIntoView({block: "nearest"});
    } else input.removeAttribute("aria-activedescendant");
  }
  function move(d) {
    if (!state.shown.length) return;
    select(Math.max(0, Math.min(state.shown.length - 1, state.at + d)));
  }

  function open(on) {
    if (on === state.open) return;
    state.open = on;
    panel.hidden = !on;
    button.setAttribute("aria-expanded", String(on));
    document.body.classList.toggle("finding", on);
    if (on) {
      opener = document.activeElement;
      input.value = "";
      render();
      // Not on a touch screen at once: the keyboard would cover the list.
      if (!matchMedia("(hover: none), (pointer: coarse)").matches) input.focus({preventScroll: true});
      else panel.focus({preventScroll: true});
    } else {
      const back = opener && opener !== document.body && document.contains(opener) ? opener : $("hall");
      if (back) back.focus({preventScroll: true});
    }
  }

  function go(c) {
    if (!c || !hall()) return;
    open(false);
    state.went = c.slug;
    hall().go(c.slug);
  }

  button.addEventListener("click", () => open(!state.open));
  $("finder-close").addEventListener("click", () => open(false));
  $("finder-random").addEventListener("click", () => {
    const pool = match(cabinets(), input.value).filter(lit);
    go(surprise(pool.length ? pool : cabinets(), Math.random, hall() && hall().near));
  });
  input.addEventListener("input", render);
  list.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-slug]");
    if (b) go(cabinets().find((c) => c.slug === b.getAttribute("data-slug")));
  });
  panel.addEventListener("keydown", (e) => {
    const k = e.key;
    if (k === "Escape") { open(false); e.preventDefault(); e.stopPropagation(); return; }
    if (k === "ArrowDown" || k === "ArrowUp") { move(k === "ArrowDown" ? 1 : -1); e.preventDefault(); e.stopPropagation(); return; }
    if (k === "Enter" && document.activeElement === input) { go(state.shown[state.at]); e.preventDefault(); e.stopPropagation(); }
    // Every other key is the panel's (typing), not the hall's walking.
    e.stopPropagation();
  });
  // F or / anywhere in the hall (not while typing elsewhere) opens it.
  window.addEventListener("keydown", (e) => {
    if (state.open || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
    if (e.target && /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
    if (hall() && hall().playing) return;
    if (e.key === "/" || e.key.toLowerCase() === "f") { open(true); e.preventDefault(); e.stopPropagation(); }
  }, true);
  // A click (or tap) outside the panel closes it, except on the button that toggles it.
  document.addEventListener("pointerdown", (e) => {
    if (state.open && !panel.contains(e.target) && !button.contains(e.target)) open(false);
  }, true);

  /* The controller, from hall.js each frame while the panel is open (or Y to
     open it): {y, a, b, up, down} are presses this frame. */
  function pad(p) {
    if (p.y) { open(!state.open); return; }
    if (!state.open) return;
    if (p.b) open(false);
    else if (p.a) go(state.shown[state.at]);
    else if (p.up || p.down) move(p.down ? 1 : -1);
  }

  window.__hallFinder = {open, pad, state, get isOpen() { return state.open; }};
})(typeof window !== "undefined" ? window : globalThis);
