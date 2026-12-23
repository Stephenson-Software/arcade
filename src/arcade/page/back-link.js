// arcade's way back. arcade adds this to every game's index page
// (src/arcade/hosting/page_hook.py). On a game's opening screen it shows one
// small link in a free corner: to the game's cabinet for a visitor who came
// from the hall, to the list of games for everyone else. The first key press
// or press on the game takes it away, so it covers nothing during play.
// A game with an arcade link of its own keeps that one, pointed the same way.
// In a frame (the portal, the hall) it does nothing: the page around it has
// its own way back. Every link is marked data-arcade-back, which real-play.js
// does not count as playing.
(function () {
  "use strict";
  try {
    var script = document.currentScript;
    if (!script || window.top !== window || window.__arcadeBackLink) return;
    window.__arcadeBackLink = true;

    var LIST = "https://danielstephenson.dev/play";
    var HALL = "https://play.danielstephenson.dev/hall/";
    var ARCADE = ["https://play.danielstephenson.dev", "https://arcade.danielstephenson.dev"];
    var MARK = "data-arcade-back";
    var CONTROLS = "a,button,input,select,textarea,summary,label,[role=button],[role=link],[role=slider],[onclick]";
    var CHECKS = [300, 1000, 3000, 6000]; // ms after load: many games draw their first screen late

    var origin = "";
    try { origin = new URL(document.referrer).origin; } catch (e) { /* no referrer */ }
    var fromHall = ARCADE.indexOf(origin) >= 0;
    var target = fromHall ? HALL + "?at=" + encodeURIComponent(script.dataset.arcadeGame || "") : LIST;

    // The game's own link to the arcade: its front page, the hall or the list.
    var isArcadeLink = function (a) {
      try {
        var url = new URL(a.href);
        if (url.origin + url.pathname.replace(/\/$/, "") === LIST) return true;
        return ARCADE.indexOf(url.origin) >= 0 && /^\/(hall\/?)?$/.test(url.pathname);
      } catch (e) {
        return false;
      }
    };
    var adopt = function (a) {
      a.setAttribute(MARK, "");
      if (a.href !== target) a.href = target;
    };
    var onScreen = function (a) {
      var r = a.getBoundingClientRect();
      return r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 &&
        r.top < window.innerHeight && r.left < window.innerWidth && getComputedStyle(a).visibility !== "hidden";
    };
    var ownLinkShows = function () {
      var shows = false;
      Array.prototype.forEach.call(document.querySelectorAll("a[href]"), function (a) {
        if (a === link || !isArcadeLink(a)) return;
        adopt(a);
        if (onScreen(a)) shows = true;
      });
      return shows;
    };

    var link = document.createElement("a");
    link.href = target;
    link.setAttribute(MARK, "");
    link.textContent = fromHall ? "\u2190 Arcade" : "\u2190 All games";
    // Set one by one: a page's own rules cannot restyle it, and a page whose
    // policy forbids style attributes still allows this.
    var style = function (values) {
      Object.keys(values).forEach(function (name) { link.style.setProperty(name, values[name], "important"); });
    };
    style({
      "all": "initial", "position": "fixed", "z-index": "2147483647", "box-sizing": "border-box",
      "height": "40px", "padding": "0 8px", "border-radius": "8px", "cursor": "pointer",
      "font": "600 13px/40px system-ui, sans-serif", "white-space": "nowrap", "text-decoration": "none",
      "color": "#fff", "background": "rgba(17, 20, 28, 0.78)", "box-shadow": "0 0 0 1px rgba(255, 255, 255, 0.35)",
      "touch-action": "manipulation", "visibility": "hidden", "min-width": "40px", "text-align": "center"
    });
    link.addEventListener("focus", function () { style({ "outline": "3px solid #8ab4ff" }); });
    link.addEventListener("blur", function () { style({ "outline": "none" }); });
    // A press on the link is not one on the game under it.
    ["pointerdown", "mousedown", "touchstart", "pointerup", "mouseup", "touchend", "click"].forEach(
      function (name) { link.addEventListener(name, function (e) { e.stopPropagation(); }, { passive: true }); }
    );
    // Of the keys only Enter is the link's; with the focus on it, the rest still play.
    link.addEventListener("keydown", function (e) { if (e.key === "Enter") e.stopPropagation(); });

    // Where it can go, best first: a corner with its words, then a corner as an
    // arrow alone, then along the edges as an arrow, from the top.
    var WORDS = link.textContent;
    var ARROW = "\u2190";
    var MARGIN = 4, SIZE = 40, STEP = 20; // px
    var CORNERS = [["top", "left"], ["top", "right"], ["bottom", "left"], ["bottom", "right"]];
    // A corner arcade knows to be clear on this game's canvas comes first.
    var known = script.dataset.arcadeCorner;
    CORNERS.sort(function (a, b) { return (b.join(" ") === known) - (a.join(" ") === known); });
    var spot = function (edge, side, text, fromEdge, fromSide) {
      return { edge: edge, side: side, text: text, fromEdge: fromEdge || MARGIN, fromSide: fromSide || MARGIN };
    };
    var steps = function (length) { // the places along an edge, clear of its corners
      var found = [];
      for (var at = MARGIN + STEP; at + SIZE + MARGIN < length; at += STEP) found.push(at);
      return found;
    };
    var places = function () {
      var inCorners = function (text) { return CORNERS.map(function (c) { return spot(c[0], c[1], text); }); };
      var along = function (edge) {
        return steps(window.innerWidth).map(function (x) { return spot(edge, "left", ARROW, MARGIN, x); });
      };
      var found = inCorners(WORDS).concat(inCorners(ARROW), along("top"));
      steps(window.innerHeight).forEach(function (y) {
        found.push(spot("top", "left", ARROW, y), spot("top", "right", ARROW, y));
      });
      return found.concat(along("bottom"));
    };
    var place = function (where) {
      ["top", "right", "bottom", "left"].forEach(function (side) {
        var px = side === where.edge ? where.fromEdge : side === where.side ? where.fromSide : null;
        link.style.setProperty(side, px === null ? "auto" : "calc(" + px + "px + env(safe-area-inset-" + side + ", 0px))", "important");
      });
      if (link.textContent !== where.text) link.textContent = where.text;
    };
    link.setAttribute("aria-label", WORDS.slice(2));
    link.title = WORDS.slice(2);

    var overlaps = function (a, b) {
      return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    };
    // Seen by the visitor? (Not every browser here has checkVisibility.)
    var isShown = function (el) {
      return el.checkVisibility
        ? el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })
        : getComputedStyle(el).visibility !== "hidden";
    };
    // Everything on the screen the link should not cover: [box, cost], where a
    // control costs Infinity and words cost by the size of their letters, so
    // that a game's name is the last to be covered. Measured from the boxes, not
    // by hit testing, which misses what ignores the pointer. A game's own canvas
    // cannot be read.
    var PICTURE = 24; // as much as a line of letters 24 px high
    var obstacles = function () {
      var found = [];
      var add = function (rects, cost) {
        Array.prototype.forEach.call(rects, function (r) {
          if (r.width && r.height && r.bottom > 0 && r.right > 0 && r.top < window.innerHeight && r.left < window.innerWidth) found.push([r, cost]);
        });
      };
      Array.prototype.forEach.call(document.querySelectorAll(CONTROLS), function (el) {
        if (el !== link && isShown(el)) add(el.getClientRects(), Infinity);
      });
      Array.prototype.forEach.call(document.querySelectorAll("img,svg"), function (el) {
        var r = el.getBoundingClientRect();
        var backdrop = r.width * r.height > (window.innerWidth * window.innerHeight) / 2;
        if (!backdrop && isShown(el)) add([r], PICTURE);
      });
      var words = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      var range = document.createRange();
      for (var node = words.nextNode(); node; node = words.nextNode()) {
        var parent = node.parentElement;
        if (!node.data.trim() || !parent || parent === link || /^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(parent.tagName)) continue;
        range.selectNodeContents(node);
        if (isShown(parent)) add(range.getClientRects(), parseFloat(getComputedStyle(parent).fontSize) || 16);
      }
      return found;
    };
    var cost = function (found) {
      var box = link.getBoundingClientRect();
      return found.reduce(function (worst, o) { return o[1] > worst && overlaps(o[0], box) ? o[1] : worst; }, 0);
    };

    // The first free place; failing that, the one over the smallest words (the
    // link goes at the first press); never one over a control.
    var cheapest = function (found) {
      var best = null, least = Infinity;
      var spots = places();
      for (var i = 0; i < spots.length && least > 0; i++) {
        place(spots[i]);
        var here = cost(found);
        if (here < least) { least = here; best = spots[i]; }
      }
      return best;
    };

    var done = false;
    var at = null;
    var show = function () {
      if (done || !document.body) return;
      if (ownLinkShows()) {
        if (link.parentNode) link.parentNode.removeChild(link);
        at = null;
        return;
      }
      if (!link.parentNode) document.body.appendChild(link);
      var found = obstacles();
      if (at && !cost(found)) return; // still free: never move it without a reason
      at = cheapest(found);
      if (at) place(at);
      style({ "visibility": at ? "visible" : "hidden" });
    };

    var events = ["keydown", "pointerdown", "mousedown", "touchstart"];
    var options = { capture: true, passive: true };
    // Moving the focus or holding a modifier is not yet playing (as in real-play.js).
    var notPlay = ["Tab", "Shift", "Control", "Alt", "AltGraph", "Meta", "CapsLock"];
    var onInput = function (event) {
      try {
        if (!event.isTrusted) return;
        if (event.type === "keydown" && notPlay.indexOf(event.key) >= 0) return;
        var path = event.composedPath ? event.composedPath() : [event.target];
        var onLink = path.some(function (node) { return node && node.nodeType === 1 && node.hasAttribute(MARK); });
        if (onLink && (event.type !== "keydown" || event.key === "Enter")) return;
        done = true;
        if (link.parentNode) link.parentNode.removeChild(link);
        events.forEach(function (name) { window.removeEventListener(name, onInput, options); });
        window.removeEventListener("resize", show);
      } catch (e) { /* never disturb the game */ }
    };
    events.forEach(function (name) { window.addEventListener(name, onInput, options); });

    // A link the game shows later (a menu, an end screen) goes the same way.
    window.addEventListener("click", function (event) {
      try {
        var a = event.target && event.target.closest && event.target.closest("a[href]");
        if (a && isArcadeLink(a)) adopt(a);
      } catch (e) { /* the link then goes where the game sent it */ }
    }, options);

    var start = function () {
      CHECKS.forEach(function (ms) {
        setTimeout(function () { try { show(); } catch (e) { /* no link; the game carries on */ } }, ms);
      });
      window.addEventListener("resize", show);
    };
    if (document.readyState === "complete") start();
    else window.addEventListener("load", start);
  } catch (e) { /* the game must be unaffected */ }
})();
