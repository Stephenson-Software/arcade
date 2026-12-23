// arcade's real-play counter. arcade adds this to every game's index page
// (src/arcade/hosting/page_hook.py). At the first key press, pointer or touch
// press, or gamepad button, it tells the game's own host that someone is
// playing, and then says when the play has lasted 1, 5 and 15 minutes and when
// the game announces a milestone. A report is a few words from closed lists
// (src/arcade/hosting/details.py): where the page was opened from, whether this
// browser has played this game before, a length, a milestone. Never which
// key, when or by whom; there is no identifier.
//
// It keeps one thing in the browser: the day this game was last played here
// (localStorage "arcade-last-played"). A browser that asks not to be tracked
// (Do Not Track, Global Privacy Control) is left alone: nothing is kept, and
// the one report it sends is empty.
//
// A game announces a milestone listed for it in milestones.json with
//   window.dispatchEvent(new CustomEvent("arcade:reached", {detail: "level-2"}))
//
// It only listens (capture phase, passive) and never cancels an event.
(function () {
  "use strict";
  try {
    var script = document.currentScript;
    if (!script || window.__arcadeRealPlay) return;
    window.__arcadeRealPlay = true;

    var url = new URL("real-play", script.src).href;
    var presses = ["keydown", "pointerdown", "mousedown", "touchstart"];
    var moves = ["pointermove", "touchmove", "wheel"]; // playing on, but not a start
    var options = { capture: true, passive: true };
    var LAST = "arcade-last-played";
    var MINUTES = [1, 5, 15];
    var TICK = 5000;        // ms between looks at the clock
    var IDLE = 120 * 1000;  // ms without input after which the clock stops
    var started = false;
    var padTimer = null;

    var quiet = false;
    try {
      quiet = navigator.globalPrivacyControl === true || navigator.doNotTrack === "1" || window.doNotTrack === "1";
    } catch (e) { /* not said */ }

    // Where the page was opened from, as one of five words.
    var source = function () {
      try {
        if (!document.referrer) return "direct";
        var from = new URL(document.referrer);
        if (from.hostname === new URL(script.src).hostname) return "direct";
        if (/^(play|arcade)\.danielstephenson\.dev$/.test(from.hostname)) {
          return /^\/hall(\/|$)/.test(from.pathname) ? "hall" : "list";
        }
        return /(^|\.)danielstephenson\.dev$/.test(from.hostname) ? "site" : "elsewhere";
      } catch (e) {
        return "direct";
      }
    };

    // Whether this browser has played this game before, as one of three words;
    // "" when it will not say (storage blocked). Then today becomes the last day.
    var visit = function () {
      try {
        var today = new Date().toISOString().slice(0, 10);
        var last = window.localStorage.getItem(LAST);
        window.localStorage.setItem(LAST, today);
        if (last === null) return "new";
        var days = (Date.parse(today) - Date.parse(last)) / 86400000;
        return days <= 7 ? "week" : days > 7 ? "older" : "";
      } catch (e) {
        return "";
      }
    };

    var about = "";
    var send = function (more) {
      try {
        var body = quiet ? "" : about + (more || "");
        if (navigator.sendBeacon && navigator.sendBeacon(url, body)) return;
        fetch(url, { method: "POST", body: body, keepalive: true }).catch(function () {});
      } catch (e) { /* not counted; the game carries on */ }
    };

    // --- milestones: each once per page, held until the play has started ---
    var reached = {};
    var waiting = [];
    var onReached = function (event) {
      try {
        var id = event.detail;
        if (typeof id !== "string" || !/^[a-z][a-z0-9-]{1,30}$/.test(id) || reached["_" + id]) return;
        reached["_" + id] = true;
        if (started) send("&reached=" + id);
        else waiting.push(id);
      } catch (e) { /* never disturb the game */ }
    };
    if (!quiet) window.addEventListener("arcade:reached", onReached);

    // --- length: time with the page in view and the player doing something ---
    var played = 0;
    var lastInput = 0;
    var lastTick = 0;
    var pads = {};
    var touch = function () { lastInput = Date.now(); };
    var tick = function () {
      try {
        var now = Date.now();
        connected().forEach(function (pad) {
          if (pads[pad.index] !== undefined && pads[pad.index] !== pad.timestamp) lastInput = now;
          pads[pad.index] = pad.timestamp;
        });
        // A sleeping computer or a throttled tab adds at most two ticks.
        if (!document.hidden && now - lastInput < IDLE) played += Math.min(Math.max(now - lastTick, 0), 2 * TICK);
        lastTick = now;
        while (MINUTES.length && played >= MINUTES[0] * 60000) send("&minutes=" + MINUTES.shift());
        if (MINUTES.length) return;
        clearInterval(clock);
        presses.concat(moves).forEach(function (name) { window.removeEventListener(name, touch, options); });
      } catch (e) { /* the length is lost; the game carries on */ }
    };
    var clock = null;

    var start = function () {
      if (started) return;
      started = true;
      presses.forEach(function (name) { window.removeEventListener(name, onInput, options); });
      window.removeEventListener("gamepadconnected", watchPads, options);
      if (padTimer !== null) clearInterval(padTimer);
      if (quiet) return send();
      var before = visit();
      about = "from=" + source() + (before ? "&visit=" + before : "");
      send();
      waiting.forEach(function (id) { send("&reached=" + id); });
      lastInput = lastTick = Date.now();
      presses.concat(moves).forEach(function (name) { window.addEventListener(name, touch, options); });
      clock = setInterval(tick, TICK);
    };

    // A press on arcade's own way back ([data-arcade-back]) is not a play.
    var onBackLink = function (event) {
      var path = event.composedPath ? event.composedPath() : [event.target];
      return path.some(function (node) {
        return node && node.nodeType === 1 && node.hasAttribute("data-arcade-back");
      });
    };

    // Moving the focus or holding a modifier is not yet playing.
    var notPlay = ["Tab", "Shift", "Control", "Alt", "AltGraph", "Meta", "CapsLock"];

    var onInput = function (event) {
      try {
        if (event.type === "keydown" && notPlay.indexOf(event.key) >= 0) return;
        if (event.isTrusted && !onBackLink(event)) start();
      } catch (e) { /* never disturb the game */ }
    };

    // Gamepad buttons raise no events: poll, but only once a pad is there.
    var connected = function () {
      try {
        return Array.prototype.filter.call(navigator.getGamepads ? navigator.getGamepads() : [], Boolean);
      } catch (e) {
        return [];
      }
    };
    var poll = function () {
      var pressed = connected().some(function (pad) {
        return Array.prototype.some.call(pad.buttons, function (button) { return button.pressed; });
      });
      if (pressed) start();
    };
    var watchPads = function () {
      if (started || padTimer !== null) return;
      padTimer = setInterval(poll, 100);
      poll();
    };

    presses.forEach(function (name) { window.addEventListener(name, onInput, options); });
    window.addEventListener("gamepadconnected", watchPads, options);
    if (connected().length) watchPads();
  } catch (e) { /* the game must be unaffected */ }
})();
