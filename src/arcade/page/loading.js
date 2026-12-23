// arcade's loading screen for Pygame games. arcade adds this to an index page
// built by pygbag (src/arcade/hosting/page_hook.py), whose own is a line of
// blue on green. It shows the game's name, its picture and how far the
// download is, all read from the page's own elements, and goes when pygbag
// hides its box. It takes no input: a press goes through to the page, which
// waits for one before a game with sound may start.
(function () {
  "use strict";
  try {
    var script = document.currentScript;
    if (!script || window.__arcadeLoading) return;
    window.__arcadeLoading = true;

    var LOST = 5000; // ms after load without pygbag's box: not a page this knows
    var SLOW = 30000; // ms without any progress before saying so

    var make = function (tag, css, parent) {
      var element = document.createElement(tag);
      element.style.cssText = css;
      if (parent) parent.appendChild(element);
      return element;
    };
    var screen = make("div", "position:fixed;inset:0;z-index:2147483646;pointer-events:none;display:flex;" +
      "flex-direction:column;align-items:center;justify-content:center;gap:18px;padding:56px 24px;" +
      "box-sizing:border-box;background:#11141c;color:#fff;font:16px/1.4 system-ui,sans-serif;text-align:center");
    screen.setAttribute("data-arcade-loading", "");
    var title;
    if (script.dataset.arcadePicture) {
      var picture = make("img", "display:block;width:min(100%,480px);max-height:45vh;object-fit:contain;border-radius:12px", screen);
      picture.alt = script.dataset.arcadeTitle || "";
      picture.onload = function () { title.style.display = "none"; }; // the picture says it
      picture.onerror = function () { picture.remove(); };
      picture.src = script.dataset.arcadePicture;
    }
    title = make("div", "font-size:28px;font-weight:700;line-height:1.2", screen);
    title.textContent = script.dataset.arcadeTitle || "";
    var track = make("div", "width:min(100%,320px);height:8px;border-radius:4px;overflow:hidden;background:#333a4a", screen);
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-label", "Loading");
    var bar = make("div", "width:0;height:100%;border-radius:4px;background:#8ab4ff", track);
    var words = make("div", "min-height:1.4em;color:#d5dae6", screen);
    words.setAttribute("role", "status");
    document.documentElement.appendChild(screen);

    var say = function (text) { if (words.textContent !== text) words.textContent = text; };
    var shown = 0;
    var changed = Date.now();
    var reach = function (percent) { // never backwards: pygbag starts its count again
      if (percent <= shown) return;
      shown = percent;
      changed = Date.now();
      bar.style.width = percent + "%";
      track.setAttribute("aria-valuenow", String(Math.round(percent)));
    };
    var close = function () {
      clearInterval(timer);
      screen.remove();
    };

    var loaded = 0;
    var look = function () {
      var box = document.getElementById("infobox");
      if (!box) {
        if (document.readyState === "complete") {
          loaded = loaded || Date.now();
          if (Date.now() - loaded > LOST) close();
        }
        return;
      }
      if (box.style.display === "none" || getComputedStyle(box).display === "none") return close();
      if (/ready to start/i.test(box.textContent)) {
        reach(100);
        track.style.visibility = "hidden";
        return say("Tap or click to start");
      }
      var progress = document.getElementById("progress");
      var status = document.getElementById("status");
      var stage = status ? status.textContent : "";
      if (/download/i.test(stage)) {
        // The bar's last fifth is for starting, which pygbag does not measure.
        if (progress && progress.max > 1) reach(Math.min(80, (80 * progress.value) / progress.max));
        say(Date.now() - changed > SLOW ? "Still downloading\u2026" : "Downloading\u2026");
      } else {
        reach(/install/i.test(box.textContent) ? 95 : 88);
        say(Date.now() - changed > SLOW ? "Still starting\u2026" : "Starting\u2026");
      }
    };
    var timer = setInterval(function () {
      try { look(); } catch (e) { close(); }
    }, 100);
  } catch (e) { /* the game must be unaffected */ }
})();
