// Unit tests for src/arcade/hall_assets/hall-finder.js, under plain node (no
// dependencies). tests/test_hall.py runs it with a layout from arcade.hall and
// what the list page's search (arcade.filters) finds for some queries:
//   node tests/browser/hall_finder_test.cjs <case.json>
// case.json: {"layout": <layout.json>, "expected": {"<query>": ["<slug>", ...]}}
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const F = require(path.join(__dirname, "..", "..", "src", "arcade", "hall_assets", "hall-finder.js"));

const {layout, expected} = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const cabs = layout.cabinets;
let failures = 0;
function test(name, fn) {
  try { fn(); console.log("ok", name); } catch (e) { failures++; console.log("FAIL", name, "\n ", e.message); }
}

test("finds what the list page's search finds, for the same words (parity)", () => {
  for (const [q, slugs] of Object.entries(expected)) {
    assert.deepStrictEqual(F.match(cabs, q).map((c) => c.slug).sort(), slugs.slice().sort(), JSON.stringify(q));
  }
});

test("lists by title, and an empty search is every game", () => {
  const all = F.match(cabs, "   ");
  assert.strictEqual(all.length, cabs.length);
  const titles = all.map((c) => c.title.toLowerCase());
  assert.deepStrictEqual(titles, titles.slice().sort((a, b) => a.localeCompare(b)));
});

test("continue playing: the remembered slugs that are live cabinets, in order, once each", () => {
  const live = cabs.filter((c) => c.deployed);
  const soon = cabs.find((c) => !c.deployed);
  const slugs = [live[2].slug, "gone-game", live[0].slug, soon ? soon.slug : "x", live[2].slug];
  assert.deepStrictEqual(F.recent(cabs, slugs).map((c) => c.slug), [live[2].slug, live[0].slug]);
});

test("the remembered list is read as the list page writes it, and nonsense is nothing", () => {
  const store = (v) => ({getItem: () => v});
  assert.deepStrictEqual(F.readRecent(store('["a","b"]')), ["a", "b"]);
  assert.deepStrictEqual(F.readRecent(store('["a",3,null,"c"]')), ["a", "c"]);
  for (const v of ["{", '{"a":1}', null, "42"]) assert.deepStrictEqual(F.readRecent(store(v)), []);
  assert.deepStrictEqual(F.readRecent({getItem: () => { throw new Error("blocked"); }}), []);
  assert.deepStrictEqual(F.readRecent(null), []);
});

test("surprise me: a live game, never the one already here when there is another", () => {
  const live = cabs.filter((c) => c.deployed);
  for (let i = 0; i < 50; i++) {
    const r = i / 50;
    const c = F.surprise(cabs, () => r, live[0].slug);
    assert.ok(c && c.deployed && c.slug !== live[0].slug, String(r));
  }
  // The very top of the random range still picks one.
  assert.ok(F.surprise(cabs, () => 0.9999999, null));
  // Only one live game: it, even if it is here.
  assert.strictEqual(F.surprise([live[0]], () => 0.5, live[0].slug).slug, live[0].slug);
  assert.strictEqual(F.surprise(cabs.filter((c) => !c.deployed), () => 0.5, null), null);
  assert.strictEqual(F.surprise([], () => 0.5, null), null);
});

process.exit(failures ? 1 : 0);
