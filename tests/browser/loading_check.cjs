// Checks arcade's loading screen for Pygame games (src/arcade/page/loading.js)
// in a real browser, on a made-up page with pygbag's elements: no network.
//
//   NODE_PATH=<dir with playwright> node tests/browser/loading_check.cjs
//
// PLAYWRIGHT_CHROMIUM may name the browser to run. Exits 1 on a failed check.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const {chromium} = require("playwright");

const SCRIPT = fs.readFileSync(path.join(__dirname, "..", "..", "src", "arcade", "page", "loading.js"), "utf8");
const GAME = "https://rps.play.danielstephenson.dev/";
const PAGE = `<!doctype html><head><script src="/loading.js" data-arcade-title="Rock &amp; Paper" data-arcade-picture="/none.png"></script></head>
  <body><div id="transfer" hidden><div id="status">Downloading...</div><progress id="progress" value="0" max="100"></progress></div>
  <div id="infobox" style="display:block">Loading, please wait ...</div></body>`;

(async () => {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM || undefined});
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  let html = PAGE;
  await page.route("**/*", (route) => {
    const url = route.request().url();
    if (url.endsWith("loading.js")) return route.fulfill({contentType: "text/javascript", body: SCRIPT});
    if (url.endsWith(".png")) return route.fulfill({status: 404, body: ""});
    return route.fulfill({contentType: "text/html", body: html});
  });
  const seen = async (change) => {
    await page.evaluate(change || (() => {}));
    await page.waitForTimeout(250);
    return page.evaluate(() => {
      const s = document.querySelector("[data-arcade-loading]");
      return s && [s.innerText.split(/\n+/).filter(Boolean), Number(s.querySelector("[role=progressbar]").getAttribute("aria-valuenow"))];
    });
  };
  await page.goto(GAME);
  assert.deepStrictEqual(await seen(), [["Rock & Paper", "Downloading\u2026"], 0]);
  assert.strictEqual(await page.$("[data-arcade-loading] img"), null, "a missing picture goes");
  assert.strictEqual((await seen(() => { document.getElementById("progress").value = 50; }))[1], 40);
  assert.deepStrictEqual(await seen(() => {
    document.getElementById("progress").max = 1;
    document.getElementById("progress").value = 0;
    document.getElementById("status").textContent = "Running...";
  }), [["Rock & Paper", "Starting\u2026"], 88], "never backwards");
  assert.strictEqual((await seen(() => { document.getElementById("infobox").innerText = "Ready to start ! Please click/touch page"; }))[0][1],
    "Tap or click to start");
  await page.evaluate(() => addEventListener("pointerdown", () => { window.pressed = true; }));
  await page.mouse.click(195, 420);
  assert(await page.evaluate(() => window.pressed), "a press goes through");
  assert.strictEqual(await seen(() => { document.getElementById("infobox").style.display = "none"; }), null, "gone when the game starts");
  html = PAGE.replace('id="infobox"', 'id="other"');
  await page.goto(GAME);
  await page.waitForTimeout(5600);
  assert.strictEqual(await seen(), null, "never stays on a page it does not know");
  assert.deepStrictEqual(errors, []);
  console.log("ok   loading screen");
  await browser.close();
})().catch((e) => { console.log("FAIL " + e.message); process.exit(1); });
