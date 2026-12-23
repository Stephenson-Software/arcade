// Checks arcade's way back (src/arcade/page/back-link.js) in a real browser, on
// made-up game pages: no network, no server.
//
//   NODE_PATH=<dir with playwright> node tests/browser/back_link_check.cjs
//
// PLAYWRIGHT_CHROMIUM may name the browser to run. Exits 1 on a failed check.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const {chromium} = require("playwright");

const SCRIPT = fs.readFileSync(path.join(__dirname, "..", "..", "src", "arcade", "page", "back-link.js"), "utf8");
const GAME = "https://rps.play.danielstephenson.dev/";
const LIST = "https://danielstephenson.dev/play";
const HALL = "https://play.danielstephenson.dev/hall/?at=rps";
const TAG = '<script defer src="/__arcade__/back-link.js" data-arcade-game="rps"></script>';
const corner = (css, html) => `<div style="position:fixed;${css};width:130px;height:50px">${html}</div>`;
const button = (css) => corner(css, '<button style="width:130px;height:50px">Go</button>');
const BARS = ["top", "bottom"].map((edge) => `<button style="position:fixed;${edge}:0;left:0;width:100%;height:60px">Go</button>`).join("");
const CORNERS = ["top:0;left:0", "top:0;right:0", "bottom:0;left:0", "bottom:0;right:0"];

(async () => {
  const browser = await chromium.launch({executablePath: process.env.PLAYWRIGHT_CHROMIUM || undefined});
  let failed = 0;
  const check = async (name, {body = "<canvas></canvas>", head = "", tag = TAG, referer, framed = false}, test) => {
    const context = await browser.newContext({viewport: {width: 390, height: 844}});
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e)));
    await context.route("**/*", (route) => {
      const url = route.request().url();
      if (url.endsWith("back-link.js")) return route.fulfill({contentType: "text/javascript", body: SCRIPT});
      const html = url === GAME ? `<!doctype html><head>${head}${tag}</head><body>${body}</body>`
        : `<!doctype html><body>${framed ? `<iframe src="${GAME}"></iframe>` : ""}</body>`;
      return route.fulfill({contentType: "text/html", body: html});
    });
    try {
      await page.goto(framed ? LIST : GAME, {referer});
      await page.waitForTimeout(600);
      const frame = framed ? page.frames()[1] : page;
      const links = () => frame.$$eval("[data-arcade-back]", (all) => all.map((a) => {
        const r = a.getBoundingClientRect();
        return {text: a.textContent, name: a.getAttribute("aria-label"), href: a.href, shown: getComputedStyle(a).visibility === "visible",
          x: r.left, y: r.top, left: r.left < 195, top: r.top < 400, right: r.right, bottom: r.bottom};
      }));
      await test(await links(), page, links);
      assert.deepStrictEqual(errors, []);
      console.log("ok   " + name);
    } catch (e) {
      failed++;
      console.log("FAIL " + name + "\n     " + e.message.split("\n").join("\n     "));
    }
    await context.close();
  };

  await check("a visitor from nowhere is sent to the list", {}, ([a, ...more]) => {
    assert.deepStrictEqual([a.text, a.href, a.shown, more.length], ["\u2190 All games", LIST, true, 0]);
    assert(a.left && a.top && a.right <= 108 && a.bottom <= 44, "P32 keeps 108 x 44 px clear");
  });
  await check("a corner known to be clear comes first", {tag: TAG.replace("<script", '<script data-arcade-corner="top right"')},
    ([a]) => assert.deepStrictEqual([a.left, a.top], [false, true]));
  await check("a visitor from the hall goes back to the cabinet",
    {referer: "https://play.danielstephenson.dev/hall/"}, ([a]) => {
      assert.deepStrictEqual([a.text, a.href], ["\u2190 Arcade", HALL]);
    });
  await check("another site is not the hall", {referer: "https://example.com/"}, ([a]) => assert.strictEqual(a.href, LIST));
  await check("nothing in a frame", {framed: true}, (links) => assert.deepStrictEqual(links, []));
  await check("the game's own link is used", {
    body: '<a href="https://play.danielstephenson.dev/hall/?at=rps">Arcade</a><a href="https://github.com/">Source</a>',
  }, (links) => assert.deepStrictEqual(links.map((a) => [a.text, a.href]), [["Arcade", LIST]]));
  await check("the game's own link off the screen is not enough", {
    body: `<div style="height:3000px"></div><a href="${LIST}">More</a>`,
  }, (links) => assert.deepStrictEqual(links.map((a) => a.text), ["More", "\u2190 All games"]));
  await check("it takes a corner without a control", {body: button(CORNERS[0]) + button(CORNERS[1])},
    ([a]) => assert.deepStrictEqual([a.shown, a.left, a.top], [true, true, false]));
  await check("words that ignore the pointer count",
    {body: corner(CORNERS[0] + ";pointer-events:none", "A note for the player")},
    ([a]) => assert.deepStrictEqual([a.left, a.top], [false, true]));
  await check("with every corner taken, an arrow alone goes in a gap between them",
    {body: button(CORNERS[0]) + CORNERS.slice(1).map((c) => corner(c, "Some words to read here")).join("")},
    ([a]) => assert.deepStrictEqual([a.shown, a.text, a.name, a.top, a.x >= 130 && a.right <= 260], [true, "\u2190", "All games", true, true]));
  await check("an arrow alone is used in a corner too small for the words",
    {body: ["top", "bottom"].map((edge) => `<button style="position:fixed;${edge}:0;left:50px;right:50px;height:60px">Go</button>`).join("")},
    ([a]) => assert.deepStrictEqual([a.shown, a.text, a.left, a.top], [true, "\u2190", true, true]));
  await check("the game's name is the last to be covered", {
    body: '<h1 style="position:fixed;inset:0 0 auto 0;margin:0;font-size:44px;line-height:60px;height:180px;overflow:hidden;word-break:break-all">' +
      "THENAME".repeat(20) + '</h1><div style="position:fixed;inset:180px 0 0 0;overflow:hidden;font-size:14px;line-height:20px;word-break:break-all">' +
      "smallwords".repeat(400) + "</div>",
  }, ([a]) => assert.deepStrictEqual([a.shown, a.y >= 180], [true, true]));
  await check("a side of the screen is used when its top and bottom are taken",
    {body: BARS}, ([a]) => assert.deepStrictEqual([a.shown, a.text, a.y >= 60 && a.bottom <= 784], [true, "\u2190", true]));
  await check("a control is never covered", {body: '<button style="position:fixed;inset:0;width:100%;height:100%">Go</button>'},
    ([a]) => assert.strictEqual(a.shown, false));
  await check("the first press takes it away, for good", {}, async (_, page, links) => {
    await page.keyboard.press("Tab");
    assert.strictEqual((await links()).length, 1, "Tab is not playing");
    await page.keyboard.press("w");
    await page.setViewportSize({width: 800, height: 600});
    await page.waitForTimeout(800);
    assert.deepStrictEqual(await links(), []);
  });
  await check("a press on it follows it, and the game does not see it", {
    head: '<script>addEventListener("pointerdown", () => (window.pressed = true))</script>',
  }, async (_, page) => {
    await page.mouse.move(40, 20);
    await page.mouse.down();
    assert.strictEqual(await page.evaluate(() => window.pressed), undefined);
    await page.mouse.up();
    await page.waitForURL(LIST);
  });
  await check("a page that forbids inline styles still gets it, unstyled by the page", {
    head: `<meta http-equiv="Content-Security-Policy" content="style-src 'self'"><style>a{display:none}</style>`,
  }, ([a]) => assert(a.shown && a.bottom <= 44));

  await browser.close();
  process.exit(failed ? 1 : 0);
})();
