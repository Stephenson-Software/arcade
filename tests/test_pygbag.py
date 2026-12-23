"""arcade's copy of the Pygame runtime (arcade.pygbag) and the loading screen
that goes with it."""

import gzip
import hashlib
import json
import types

import pytest

from arcade import fetch_pygbag, pygbag
from arcade.hosting import page_hook
from helpers import tarBundle
from test_server import API, DOMAIN, arcade, upload  # noqa: F401
from test_server import request as send

RPS = "rps." + DOMAIN
CDN = pygbag.UPSTREAM + pygbag.RELEASE + "/"
PAGE = (
    '<html><script src="%spythons.js"></script><head><script>config={cdn:"%s"}</script></head>'
    '<body><div id="infobox">Loading</div></body>' % (CDN, CDN)
).encode()
CONTENT = {name: ("%s!" % name).encode() * 40 for name in pygbag.FILES}
CONTENT[pygbag.INDEX] = json.dumps({"-CDN-": pygbag.UPSTREAM, "pygame": "cp312/pygame.whl"}).encode()

CONTENT[pygbag.STARTUP] = b"import time\nimport inspect\nmore()\n"


def request(arcade, host, path, headers=None):  # noqa: F811
    response, body = send(arcade, "GET", host, path, headers=headers)
    return response.status, dict(response.getheaders()), body


@pytest.fixture
def held(tmp_path, monkeypatch):
    """A made-up copy of the release, fetched and checked like the real one."""
    files = {n: hashlib.sha256(d).hexdigest() for n, d in CONTENT.items()}
    for module in (pygbag, fetch_pygbag):
        monkeypatch.setattr(module, "FILES", files)
    fetch_pygbag.fetch(str(tmp_path / "rt"), get=lambda url: CONTENT[url[len(pygbag.UPSTREAM) :]])
    return str(tmp_path / "rt")


@pytest.fixture
def serving(held, arcade):  # noqa: F811
    arcade.pygbag.__init__(held, "https://" + DOMAIN)
    assert upload(arcade, "rps", body=tarBundle({"index.html": PAGE, "version.txt": b"1.0.0\n"}))[0].status in (200, 201)
    return arcade


def test_a_file_that_differs_is_refused(tmp_path):
    with pytest.raises(ValueError):
        fetch_pygbag.fetch(str(tmp_path), get=lambda url: b"something else")


def test_a_startup_script_with_nowhere_for_the_address_is_refused(monkeypatch):
    data = b"import time\n"
    monkeypatch.setitem(fetch_pygbag.FILES, pygbag.STARTUP, hashlib.sha256(data).hexdigest())
    with pytest.raises(ValueError, match="no single line"):
        fetch_pygbag.check(pygbag.STARTUP, data)


def test_a_copy_with_a_file_missing_is_not_used(tmp_path):
    runtime = pygbag.Runtime(str(tmp_path), "https://x")
    assert not runtime.ready and runtime.localise(PAGE) == PAGE
    assert not pygbag.Runtime("", "https://x").ready


def test_only_the_release_held_is_moved(held):
    runtime = pygbag.Runtime(held, "https://x")
    assert runtime.localise(PAGE).count(b"https://x/runtime/pygbag/0.9.3/") == 2
    other = PAGE.replace(b"0.9.3", b"0.9.4")
    assert runtime.localise(other) == other


def test_the_page_loads_the_runtime_from_here(serving):
    body = request(serving, RPS, "/")[2]
    assert pygbag.UPSTREAM.encode() not in body
    assert ("https://%s/runtime/pygbag/0.9.3/pythons.js" % DOMAIN).encode() in body
    assert b"/__arcade__/loading.js" in body


def test_the_files_are_kept_by_the_browser_and_open_to_every_game(serving):
    name = "0.9.3/cpython312/main.wasm"
    status, headers, body = request(serving, API, pygbag.ROUTE + name, headers={"Accept-Encoding": "gzip"})
    assert (status, gzip.decompress(body)) == (200, CONTENT[name])
    assert headers["Content-Type"] == "application/wasm" and headers["Access-Control-Allow-Origin"] == "*"
    assert headers["Cache-Control"] == "public, max-age=31536000, immutable"


def test_the_index_is_served_as_released_and_revalidated(serving):
    status, headers, body = request(serving, API, pygbag.ROUTE + pygbag.INDEX)
    assert (status, body, headers["Cache-Control"]) == (200, CONTENT[pygbag.INDEX], "no-cache")


def test_the_startup_script_asks_here_for_packages_too(serving):
    body = request(serving, API, pygbag.ROUTE + pygbag.STARTUP)[2]
    setting = b'import os\n\nos.environ["PYGPI"] = "https://%s/runtime/pygbag/"\n' % DOMAIN.encode()
    assert body == b"import time\nimport inspect\n" + setting + b"more()\n"


def test_a_file_not_held_is_still_found_and_nothing_outside_is(serving):
    for name in ("cp312/pillow-11.whl", "vt.js", "0.9.3/xtermjsixel/worker.js"):
        status, headers, _ = request(serving, API, pygbag.ROUTE + name)
        assert (status, headers["Location"]) == (302, pygbag.UPSTREAM + name)
        assert headers["Access-Control-Allow-Origin"] == "*"
    for path in ("../../etc/passwd", "cp312/../x.whl", "/evil.example/x.whl", "0.9.3/", ""):
        assert request(serving, API, pygbag.ROUTE + path)[0] == 404


def test_only_a_pygbag_page_gets_the_loading_screen():
    game = types.SimpleNamespace(slug="rock-paper-scissors", title='R"PS')
    tags = page_hook.headTags(game, PAGE)
    assert b'loading.js" data-arcade-title="R&quot;PS" data-arcade-picture="https://danielstephenson.dev/og/rock-paper-scissors-2d.png"' in tags
    assert b"loading.js" not in page_hook.headTags(game, b"<canvas></canvas>")
