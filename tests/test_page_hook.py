"""The page hook (arcade.hosting.page_hook): what arcade adds to a game's
index page as it serves it, and the real-play counter that rides on it."""

import gzip
import json
import shutil
import subprocess
import types

import pytest

from arcade.__main__ import main
from arcade.hosting import page_hook
from arcade.pages import SCRIPTS, Pages
from arcade.server import Config
from arcade.store import Store, utcToday
from helpers import TOKEN, bundleFiles, tarBundle
from test_server import API, DOMAIN, TIDEWATER, arcade, request, upload, waitFor  # noqa: F401

RPS = "rps." + DOMAIN
GAME = types.SimpleNamespace(slug="tidewater", title="Tidewater")
SCRIPT_TAGS = b"".join(
    b'<script defer src="/__arcade__/%s.js" data-arcade-game="tidewater"></script>' % name
    for name in (b"back-link", b"real-play")
)
TAG = page_hook.headTags(GAME, b"")
REPORT = "/__arcade__/real-play"
SCRIPT = "/__arcade__/real-play.js"


@pytest.mark.parametrize(
    "before, after",
    [
        (b'<!doctype html><html><head><meta charset="utf-8">', b"<script src=a.js></script></head>"),
        (b"<!DOCTYPE html>\n<html lang=en>\n<head>\n<title>a </head> b</title>\n", b"</head><body></body>"),
        (b"<head><!-- <script> --><style>p::after{content:'<body>'}</style>", b"</head>"),
        (b'<head><meta content="a > <body>" name="d">', b"</head>"),
        (b"<!doctype html><html>", b"<body><p>no head"),
        (b"<!doctype html>\n", b"<canvas></canvas>"),
        (b"", b"just text"),
        (b"", b""),
        (b"\xef\xbb\xbf<!doctype html><head>", b"</head>"),
        (b"<!doctype html><head><title>caf\xe9</title>", b"</head>\xff"),
        (b"<head>", b'<meta name="unterminated></head>'),
    ],
)
def test_where_the_tag_goes(before, after):
    assert page_hook.inject(GAME, before + after) == before + TAG + after


@pytest.mark.parametrize(
    "page",
    [
        b"\xff\xfe<\x00h\x00",
        b"<\x00h\x00t\x00",
        b"<!doctype html><!-- never closed <head>",
        b"<head><title>never closed",
        b"<!doctype html",
    ],
)
def test_a_page_it_cannot_read_is_left_alone(page):
    assert page_hook.inject(GAME, page) is page


def test_the_slug_is_escaped():
    page = page_hook.inject(types.SimpleNamespace(slug='a">b', title='<i>"'), b"<head>")
    assert b'data-arcade-game="a&quot;&gt;b"' in page
    assert b'content="&lt;i&gt;&quot;"' in page and b"<i>" not in page


def test_a_game_with_words_on_its_canvas_names_a_corner():
    game = types.SimpleNamespace(slug="forward-one", title="Forward One")
    assert page_hook.headTags(game, b"").count(b'back-link.js" data-arcade-game="forward-one" data-arcade-corner="top right"></script>') == 1


def test_a_page_over_the_cap_is_served_as_stored(tmp_path):
    path = tmp_path / "index.html"
    path.write_bytes(b"<head></head>" + b"x" * 100)
    assert Pages(maxPageBytes=50).hooked(GAME, str(path)) is None
    hooked = Pages().hooked(GAME, str(path)).body
    assert hooked.startswith(b"<head><meta ") and SCRIPT_TAGS + b"</head>" in hooked
    assert Pages().hooked(GAME, str(tmp_path / "missing")) is None


# --- link previews ----------------------------------------------------------


def test_a_bare_page_gets_every_preview_tag():
    tags = page_hook.headTags(GAME, b"<head></head>", "A caf\u00e9 & a \"boat\".").decode("ascii")
    line = "A caf&#233; &amp; a &quot;boat&quot;."
    for tag in (
        '<meta property="og:title" content="Tidewater">',
        '<meta name="description" content="%s">' % line,
        '<meta property="og:description" content="%s">' % line,
        '<meta property="og:image" content="https://danielstephenson.dev/og/tidewater.png">',
        '<meta name="twitter:card" content="summary_large_image">',
    ):
        assert tags.count(tag) == 1, tag
    assert tags.endswith(SCRIPT_TAGS.decode())


@pytest.mark.parametrize(
    "own",
    [
        b'<meta property="og:image" content="mine.png">',
        b"<META content='a > b' property='og:image'>",
        b"<meta content=mine.png property=og:image>",
        b'<meta\n  name="og:image" content="mine.png" />',
    ],
)
def test_a_game_keeps_its_own_picture(own):
    added = page_hook.headTags(GAME, b"<head>" + own + b"</head>")
    assert b"og:image" not in added and b"twitter:card" not in added
    assert b"og:title" in added


def test_a_tag_with_a_longer_name_is_another_tag():
    assert b'"og:image" ' in page_hook.headTags(GAME, b'<meta property="og:image:alt" content="x">')


def test_the_portals_names_for_pictures():
    def tags(slug):
        return page_hook.headTags(types.SimpleNamespace(slug=slug, title="T"), b"")

    assert b"/og/simple-dice-throw.png" in tags("dice")
    assert b"og:image" not in tags("mycelium")


# --- serving ----------------------------------------------------------------


@pytest.fixture
def games(arcade):  # noqa: F811
    upload(arcade)
    site = {"index.html": b"<!doctype html><head></head><body>rps</body>", "version.txt": b"1.0.0\n"}
    site["sub/index.html"] = b"<head></head>"
    # A build's own compressed copy of its index, which no longer matches once hooked.
    site["index.html.br"] = b"not really brotli"
    upload(arcade, "rps", body=tarBundle(site))
    return arcade


@pytest.mark.parametrize("host, slug", [(TIDEWATER, "tidewater"), (RPS, "rps")])
def test_both_kinds_of_index_are_hooked_and_the_bundle_is_not(games, host, slug):
    response, body = request(games, "GET", host, "/")
    assert response.status == 200
    assert ('data-arcade-game="%s"' % slug).encode() in body
    assert int(response.getheader("Content-Length")) == len(body)
    assert response.getheader("Vary") == "Accept-Encoding"
    assert "-h" in response.getheader("ETag")
    name = "index.html"
    with open(games.store.versionDirectory(slug, "1.0.0") + "/" + name, "rb") as stored:
        assert b"__arcade__" not in stored.read()


@pytest.mark.parametrize("host", [TIDEWATER, RPS])
def test_compression_head_and_revalidation(games, host):
    plain, body = request(games, "GET", host, "/")
    zipped, packed = request(games, "GET", host, "/", headers={"Accept-Encoding": "br, gzip"})
    assert zipped.getheader("Content-Encoding") == "gzip"
    assert gzip.decompress(packed) == body
    assert zipped.getheader("ETag") != plain.getheader("ETag")
    head, nothing = request(games, "HEAD", host, "/")
    assert nothing == b"" and head.getheader("Content-Length") == str(len(body))
    for response, encoding in ((plain, ""), (zipped, "gzip")):
        again, empty = request(
            games,
            "GET",
            host,
            "/",
            headers={"Accept-Encoding": encoding, "If-None-Match": response.getheader("ETag")},
        )
        assert (again.status, empty) == (304, b"")


def test_only_the_root_index_is_hooked(games):
    assert request(games, "GET", RPS, "/sub/")[1] == b"<head></head>"


def test_the_switch_turns_it_all_off(games):
    hooked = request(games, "GET", RPS, "/")[0].getheader("ETag")
    games.config.pageHook = False
    response, body = request(games, "GET", RPS, "/", headers={"If-None-Match": hooked})
    assert response.status == 200 and b"__arcade__" not in body
    assert request(games, "GET", RPS, SCRIPT)[0].status == 404
    assert request(games, "POST", RPS, REPORT, b"")[0].status == 405


def test_the_switch_is_read_from_the_environment():
    assert Config.fromEnvironment({}).pageHook is True
    assert Config.fromEnvironment({"ARCADE_PAGE_HOOK": "off"}).pageHook is False
    with pytest.raises(ValueError):
        Config.fromEnvironment({"ARCADE_PAGE_HOOK": "maybe"})


def test_the_script_is_served_on_game_hosts_only(games):
    for host in (TIDEWATER, RPS):
        response, body = request(games, "GET", host, SCRIPT)
        assert response.status == 200 and body.startswith(b"// arcade's real-play counter")
        assert response.getheader("Content-Type").startswith("text/javascript")
        tag = response.getheader("ETag")
        assert request(games, "GET", host, SCRIPT, headers={"If-None-Match": tag})[0].status == 304
    assert request(games, "GET", API, SCRIPT)[0].status == 404
    assert request(games, "GET", RPS, REPORT)[0].status == 404
    assert request(games, "POST", RPS, "/__arcade__/other", b"")[0].status == 405


# --- real plays -------------------------------------------------------------


def report(arcade, host=RPS, body=b"", **headers):  # noqa: F811
    return request(arcade, "POST", host, REPORT, body, {k.replace("_", "-"): v for k, v in headers.items()})


def today(arcade, slug="rps"):  # noqa: F811
    return arcade.store.realDaily(slug).get(utcToday().isoformat(), 0)


def test_one_real_play_per_visitor_per_game_per_day(games):
    assert report(games)[0].status == 204
    assert waitFor(lambda: today(games) == 1)
    report(games)
    report(games, User_Agent="Mozilla/5.0 (another)")
    assert waitFor(lambda: today(games) == 2)
    report(games, host=TIDEWATER)
    assert waitFor(lambda: today(games, "tidewater") == 1)
    assert today(games) == 2
    # Measure only: page plays and the public API know nothing of it.
    assert games.store.plays("rps") == 0
    assert b"real" not in request(games, "GET", API, "/api/games")[1]
    assert games.reporter.events == []


@pytest.mark.parametrize("agent", ["", "curl/8.0", "arcade-watch", "Mozilla/5.0 HeadlessChrome/1"])
def test_what_is_not_a_person_is_not_a_real_play(games, agent):
    assert report(games, User_Agent=agent)[0].status == 204
    report(games)
    assert waitFor(lambda: today(games) >= 1)
    assert today(games) == 1


def test_a_report_body_is_limited(games):
    response = report(games, body=b"x" * 2000)[0]
    assert response.status == 413 and response.getheader("Connection") == "close"
    assert today(games) == 0


def test_a_report_leaves_the_connection_usable(games):
    import http.client

    connection = http.client.HTTPConnection("127.0.0.1", games.port, timeout=10)
    headers = {"Host": RPS, "User-Agent": "Mozilla/5.0"}
    for method, path, body, status in (
        ("POST", REPORT, b"tiny", 204),
        ("POST", REPORT, b"", 204),
        ("GET", "/version.txt", None, 200),
    ):
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        response.read()
        assert response.status == status
    connection.close()


def test_a_report_is_kept_as_daily_totals_and_never_served(games):
    assert report(games, body=b"from=hall&visit=new&minutes=1")[0].status == 204
    assert report(games, body=b"\xff\xfe=\x00&from=list")[0].status == 204  # the same visitor
    day = utcToday().isoformat()
    expected = {day: {"real": 1, "from": {"hall": 1}, "visit": {"new": 1}, "minutes": {"1": 1}}}
    assert waitFor(lambda: games.store.history("rps") == expected)
    for path in ("/.play-history-%s.json" % day[:4], "/../.play-history-%s.json" % day[:4]):
        assert request(games, "GET", RPS, path)[0].status == 404
    assert b"minutes" not in request(games, "GET", API, "/api/games")[1]


def test_an_undeployed_game_counts_nothing(games):
    assert report(games, host="pthreads." + DOMAIN)[0].status == 404
    assert games.store.realDaily("pthreads") == {}


def test_real_days_are_pruned_like_plays(tmp_path):
    import datetime

    store = Store(str(tmp_path))
    start = datetime.date(2026, 1, 1)
    for n in range(40):
        store.addRealPlay("rps", today=start + datetime.timedelta(days=n))
    assert len(store.realDaily("rps")) == 35
    assert store.daily("rps") == {} and store.plays("rps") == 0


def test_the_command_compares_loads_with_real_plays(tmp_path, capsys):
    store = Store(str(tmp_path))
    store.addPlay("rps")
    store.addPlay("rps")
    store.addPlay("cave")
    store.addRealPlay("rps")
    assert main(["real-plays", "--data", str(tmp_path)]) == 0
    rows = [line.split() for line in capsys.readouterr().out.splitlines()[1:]]
    day = utcToday().isoformat()
    assert rows == [[day, "cave", "1", "0"], [day, "rps", "2", "1"]]
    assert main(["real-plays", "--data", str(tmp_path / "nowhere")]) == 1


# --- the script -------------------------------------------------------------

HARNESS = """
const listeners = {};
const sent = [];
const kept = STORED;
global.window = {
  addEventListener: (n, f) => (listeners[n] = f),
  removeEventListener: (n, f) => { if (listeners[n] === f) delete listeners[n]; },
  localStorage: { getItem: (k) => (k in kept ? kept[k] : null), setItem: (k, v) => { kept[k] = v; } },
};
global.document = { currentScript: { src: "https://rps.example.com/__arcade__/real-play.js" }, referrer: REFERRER, hidden: false };
let now = Date.parse("2026-12-22T12:00:00Z");
globalThis.Date = class extends Date {
  constructor(...given) { given.length ? super(...given) : super(now); }
  static now() { return now; }
};
let tick = null;
global.setInterval = (f, ms) => { if (ms === 100) { return 1; } tick = f; return 2; };
global.clearInterval = (id) => { if (id === 2) tick = null; };
const pads = [];
Object.defineProperty(global, "navigator", {
  value: { sendBeacon: (u, body) => (sent.push([u, body]), true), getGamepads: () => pads, ...EXTRA },
});
require(process.argv[1]);
const node = (back) => ({ nodeType: 1, hasAttribute: () => back });
const fire = (name, isTrusted, back, key) =>
  listeners[name] && listeners[name]({ type: name, key, isTrusted, composedPath: () => [node(false), node(back)] });
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.parametrize(
    "steps, count",
    [
        ('fire("keydown", false, false); fire("pointerdown", true, true);', 0),
        ('fire("keydown", true, false); fire("keydown", true, false); fire("pointerdown", true, false);', 1),
        ('fire("touchstart", true, false);', 1),
        ('for (const k of ["Tab", "Shift", "Control", "Alt", "Meta"]) fire("keydown", true, false, k);', 0),
        ('fire("keydown", true, false, "Tab"); fire("keydown", true, false, "w");', 1),
        ('pads.push({buttons: [{pressed: false}]}); listeners.gamepadconnected();', 0),
        ('pads.push({buttons: [{pressed: true}]}); listeners.gamepadconnected();', 1),
    ],
)
def test_the_script_reports_once_and_only_real_input(steps, count):
    assert [url for url, _ in run(steps)[0]] == ["https://rps.example.com/__arcade__/real-play"] * count


def run(steps, referrer="", stored=None, navigator=None):
    """What the script sent, [[address, body]], and what it left in storage."""
    program = HARNESS
    for name, value in (("STORED", stored or {}), ("REFERRER", referrer), ("EXTRA", navigator or {})):
        program = program.replace(name, json.dumps(value))
    program += steps + "console.log(JSON.stringify([sent, kept])); process.exit(0);"
    out = subprocess.run(
        ["node", "-e", program, SCRIPTS + "/real-play.js"], capture_output=True, text=True, timeout=30, check=True
    )
    return json.loads(out.stdout)


def bodies(steps, **about):
    return [body for _, body in run(steps, **about)[0]]


needsNode = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
PRESS = 'fire("keydown", true, false, "w");'
# `wait(minutes, playing)`: time passing in 5-second ticks.
WAIT = "const wait = (m, playing) => { for (let i = 0; i < m * 12 && tick; i++) { now += 5000; if (playing) " + PRESS + " tick(); } };"


@needsNode
@pytest.mark.parametrize(
    "referrer, source",
    [
        ("", "direct"),
        ("https://rps.example.com/", "direct"),
        ("https://play.danielstephenson.dev/", "list"),
        ("https://play.danielstephenson.dev/hall/?at=rps", "hall"),
        ("https://arcade.danielstephenson.dev/hall", "hall"),
        ("https://danielstephenson.dev/", "site"),
        ("https://notdanielstephenson.dev/", "elsewhere"),
        ("https://example.org/a?b=secret", "elsewhere"),
    ],
)
def test_the_script_says_where_the_page_was_opened_from(referrer, source):
    assert bodies(PRESS, referrer=referrer) == ["from=%s&visit=new" % source]


@needsNode
@pytest.mark.parametrize(
    "last, visit",
    [("2026-12-22", "week"), ("2026-12-15", "week"), ("2026-12-14", "older"), ("nonsense", None)],
)
def test_the_script_says_whether_this_browser_played_before(last, visit):
    sent, kept = run(PRESS, stored={"arcade-last-played": last})
    assert [body for _, body in sent] == ["from=direct" + ("&visit=%s" % visit if visit else "")]
    assert kept == {"arcade-last-played": "2026-12-22"}


@needsNode
def test_looking_without_playing_keeps_and_sends_nothing():
    assert run('fire("keydown", true, false, "Tab"); fire("pointermove", true, false);') == [[], {}]


@needsNode
def test_blocked_storage_leaves_the_visit_unsaid():
    broken = 'Object.defineProperty(window, "localStorage", { get() { throw new Error("blocked"); } });'
    assert bodies(broken + PRESS) == ["from=direct"]


@needsNode
@pytest.mark.parametrize("asks", [{"doNotTrack": "1"}, {"globalPrivacyControl": True}])
def test_a_browser_that_asks_not_to_be_tracked_is_left_alone(asks):
    sent, kept = run(
        PRESS + WAIT + 'if (listeners["arcade:reached"]) throw 1; wait(20, true);',
        referrer="https://danielstephenson.dev/",
        navigator=asks,
    )
    assert [body for _, body in sent] == [""] and kept == {}


@needsNode
@pytest.mark.parametrize(
    "steps, minutes",
    [
        ("wait(0.9, true);", []),
        ("wait(1, true);", ["1"]),
        ("wait(6, true);", ["1", "5"]),
        ("wait(40, true);", ["1", "5", "15"]),
        # Walked away: the clock stops two minutes after the last input ...
        ("wait(60, false);", ["1"]),
        # ... or at once when the page is out of view, and goes on from there.
        ("wait(0.5, true); document.hidden = true; wait(30, true); document.hidden = false; wait(0.25, true);", []),
        ("wait(0.5, true); document.hidden = true; wait(30, true); document.hidden = false; wait(0.5, true);", ["1"]),
        # A computer that slept for an hour did not play for one.
        ("now += 3600000; " + PRESS + " tick();", []),
        # A pad raises no events, but its timestamp moves while it is used.
        ("pads.push({index: 0, timestamp: 0, buttons: []}); for (let i = 0; i < 72; i++) { now += 5000; pads[0].timestamp++; tick(); }", ["1", "5"]),
    ],
)
def test_the_script_reports_minutes_of_play(steps, minutes):
    assert bodies(PRESS + WAIT + steps)[1:] == ["from=direct&visit=new&minutes=" + m for m in minutes]


@needsNode
def test_a_milestone_is_sent_once_and_only_after_the_play_starts():
    reach = 'const reach = (id) => listeners["arcade:reached"]({ detail: id });'
    steps = reach + 'reach("early"); reach("early");' + PRESS + 'reach("won"); reach("won"); reach("a&b"); reach(7); reach("constructor");'
    about = "from=direct&visit=new"
    assert bodies(steps) == [about] + [about + "&reached=" + m for m in ("early", "won", "constructor")]
    assert bodies(reach + 'reach("early");') == []
