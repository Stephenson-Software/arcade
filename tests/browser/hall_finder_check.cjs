// Checks the hall's "Find a game" (hall-finder.js) in a real browser.
//
//   NODE_PATH=<dir with playwright> node tests/browser/hall_finder_check.cjs <hall url> <out dir>
//
// <hall url> is a hall served by tools/hall_dev_server.py. Desktop and iPhone 13:
//   1. F (desktop) or the bar's magnifier (phone) opens it, the search box focused on a desktop;
//   2. "Continue playing" lists the remembered games that are live, in order (arcade.recent);
//   3. typing narrows the list; Enter (desktop) or a tap (phone) takes the visitor in front
//      of that cabinet, facing it (its card and play button up), and closes the panel;
//   4. keys typed into it never walk the visitor; Esc closes it;
//   5. "Surprise me" takes the visitor to a live cabinet;
//   6. the bar keeps every control on screen, on one line, at 390 and 320 px.
// Writes screenshots and <out dir>/finder.json; exits 1 on a failed check.
const {chromium, devices} = require("playwright");
const fs = require("fs");
const path = require("path");

(async () => {
  const [hallUrl, out] = process.argv.slice(2);
  fs.mkdirSync(out, {recursive: true});
  const browser = await chromium.launch({args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]});
  const results = [];
  let failed = 0;
  const check = (label, name, ok, detail) => {
    results.push({label, name, ok: !!ok, detail});
    if (!ok) failed++;
    console.log(`${ok ? "ok" : "FAIL"} ${label} ${name}`, detail === undefined ? "" : JSON.stringify(detail));
  };
  const runs = [["desktop", {viewport: {width: 1280, height: 800}}], ["iphone13", devices["iPhone 13"]], ["narrow320", Object.assign({}, devices["iPhone SE"], {viewport: {width: 320, height: 568}})]];
  for (const [label, opts] of runs) {
    const ctx = await browser.newContext(opts);
    const page = await ctx.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    await page.addInitScript(() => {
      localStorage.setItem("arcade-hall.helped", "1");
      localStorage.setItem("arcade.recent", JSON.stringify(["__none__", "__first__", "__second__"]));
    });
    await page.goto(hallUrl + "?quality=0");
    await page.waitForFunction(() => window.__hall && __hall.me && window.__hallFinder, null, {timeout: 90000});
    // Remember two real live games (the init script could not know the slugs).
    const live = await page.evaluate(() => __hall.layout.cabinets.filter((c) => c.deployed).map((c) => ({slug: c.slug, title: c.title})));
    const [first, second] = [live[3], live[0]];
    await page.evaluate(([a, b]) => localStorage.setItem("arcade.recent", JSON.stringify(["gone-game", a, b, a])), [first.slug, second.slug]);
    const touch = label !== "desktop";

    // 6. The bar.
    const vw = await page.evaluate(() => innerWidth);
    const bar = await page.evaluate(() => [...document.querySelectorAll("#bar > *")].filter((e) => e.offsetWidth && getComputedStyle(e).visibility !== "hidden")
      .map((e) => { const r = e.getBoundingClientRect(); return {id: e.id, left: Math.round(r.left), right: Math.round(r.right), mid: Math.round(r.top + r.height / 2)}; }));
    check(label, "bar fits: every control on screen, one line", bar.every((e) => e.left >= 0 && e.right <= vw) && new Set(bar.filter((e) => e.id !== "where").map((e) => e.mid)).size === 1, bar);
    check(label, "bar has the Find button", bar.some((e) => e.id === "find-btn"));
    if (label === "narrow320") { await page.screenshot({path: path.join(out, `${label}-bar.png`)}); await ctx.close(); continue; }

    // 1. Open.
    if (touch) await page.tap("#find-btn"); else { await page.focus("#hall"); await page.keyboard.press("f"); }
    await page.waitForTimeout(300);
    const opened = await page.evaluate(() => ({open: __hallFinder.isOpen, focus: document.activeElement && document.activeElement.id, expanded: document.getElementById("find-btn").getAttribute("aria-expanded")}));
    check(label, "opens", opened.open && opened.expanded === "true" && (touch || opened.focus === "finder-q"), opened);

    // 2. Continue playing.
    const rows = await page.evaluate(() => {
      const out = [];
      let section = null;
      for (const li of document.querySelectorAll("#finder-list > li")) {
        if (li.classList.contains("h")) section = li.textContent;
        else if (section === "Continue playing") out.push(li.querySelector("button").getAttribute("data-slug"));
      }
      return out;
    });
    check(label, "continue playing: the remembered live games, in order, once", JSON.stringify(rows) === JSON.stringify([first.slug, second.slug]), rows);
    await page.screenshot({path: path.join(out, `${label}-open.png`)});

    // 3. Narrow and go.
    const want = live.find((c) => c.slug !== first.slug && c.slug !== second.slug && c.title.length > 4) || live[1];
    const q = want.title.slice(0, Math.min(6, want.title.length)).toLowerCase();
    await page.fill("#finder-q", q);
    await page.waitForTimeout(200);
    const listed = await page.evaluate(() => [...document.querySelectorAll("#finder-list button[data-slug]")].map((b) => b.getAttribute("data-slug")));
    check(label, "typing narrows the list", listed.includes(want.slug) && listed.length < live.length, {q, listed});
    if (touch) await page.tap(`#finder-list button[data-slug="${want.slug}"]`);
    else {
      // Enter goes to the selected one: move the selection to it.
      const at = listed.indexOf(want.slug);
      for (let i = 0; i < at; i++) await page.keyboard.press("ArrowDown");
      await page.keyboard.press("Enter");
    }
    await page.waitForTimeout(900);
    const arrived = await page.evaluate(() => ({arrived: __hall.state.arrived, near: __hall.near, open: __hallFinder.isOpen, card: __hall.card && __hall.card.title,
      prompt: !document.getElementById("prompt").hidden}));
    check(label, "goes to that cabinet, facing it; the panel closes", arrived.arrived === want.slug && arrived.near === want.slug && !arrived.open && arrived.prompt, arrived);
    await page.screenshot({path: path.join(out, `${label}-arrived.png`)});

    // 4. Typing never walks; Esc closes.
    if (!touch) {
      await page.keyboard.press("/");
      await page.waitForTimeout(200);
      const m1 = await page.evaluate(() => __hall.me);
      await page.keyboard.down("w"); await page.waitForTimeout(500); await page.keyboard.up("w");
      await page.keyboard.press("ArrowDown");
      await page.waitForTimeout(200);
      const m2 = await page.evaluate(() => __hall.me);
      check(label, "keys typed into it do not walk", Math.hypot(m2.x - m1.x, m2.z - m1.z) < 0.01 && (await page.inputValue("#finder-q")) === "w", {moved: Math.hypot(m2.x - m1.x, m2.z - m1.z)});
      await page.keyboard.press("Escape");
      await page.waitForTimeout(200);
      check(label, "Esc closes it", !(await page.evaluate(() => __hallFinder.isOpen)));
    }

    // 5. Surprise me.
    if (touch) await page.tap("#find-btn"); else await page.click("#find-btn");
    await page.waitForTimeout(300);
    if (touch) await page.tap("#finder-random"); else await page.click("#finder-random");
    await page.waitForTimeout(900);
    const surprise = await page.evaluate(() => ({arrived: __hall.state.arrived, near: __hall.near, live: (__hall.layout.cabinets.find((c) => c.slug === __hall.state.arrived) || {}).deployed}));
    check(label, "surprise me: a live cabinet", surprise.live && surprise.near === surprise.arrived, surprise);

    check(label, "no page errors", errors.length === 0, errors);
    await ctx.close();
  }
  await browser.close();
  fs.writeFileSync(path.join(out, "finder.json"), JSON.stringify(results, null, 2));
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
