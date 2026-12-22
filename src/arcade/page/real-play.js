// arcade's real-play counter. arcade adds this to every game's index page
// (src/arcade/hosting/page_hook.py). Once per page load, at the first key
// press, pointer or touch press, or gamepad button, it tells the game's own
// host that someone is playing. It sends no data and reads nothing of the
// game's; it only listens (capture phase, passive) and never cancels an event.
(function () {
  "use strict";
  try {
    var script = document.currentScript;
    if (!script || window.__arcadeRealPlay) return;
    window.__arcadeRealPlay = true;

    var url = new URL("real-play", script.src).href;
    var events = ["keydown", "pointerdown", "mousedown", "touchstart"];
    var options = { capture: true, passive: true };
    var done = false;
    var timer = null;

    var send = function () {
      try {
        if (navigator.sendBeacon && navigator.sendBeacon(url)) return;
        fetch(url, { method: "POST", keepalive: true }).catch(function () {});
      } catch (e) { /* not counted; the game carries on */ }
    };

    var report = function () {
      if (done) return;
      done = true;
      events.forEach(function (name) { window.removeEventListener(name, onInput, options); });
      window.removeEventListener("gamepadconnected", watchPads, options);
      if (timer !== null) clearInterval(timer);
      send();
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
        if (event.isTrusted && !onBackLink(event)) report();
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
      if (pressed) report();
    };
    var watchPads = function () {
      if (done || timer !== null) return;
      timer = setInterval(poll, 100);
      poll();
    };

    events.forEach(function (name) { window.addEventListener(name, onInput, options); });
    window.addEventListener("gamepadconnected", watchPads, options);
    if (connected().length) watchPads();
  } catch (e) { /* the game must be unaffected */ }
})();
