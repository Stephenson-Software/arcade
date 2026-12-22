"""The page hook (arcade.hosting.page_hook): what arcade adds to a game's
index page as it serves it."""

import gzip
import types

import pytest

from arcade.hosting import page_hook
from arcade.pages import Pages
from arcade.server import Config
from helpers import TOKEN, bundleFiles, tarBundle
from test_server import API, DOMAIN, TIDEWATER, arcade, request, upload  # noqa: F401

RPS = "rps." + DOMAIN
GAME = types.SimpleNamespace(slug="tidewater")
TAG = b'<script defer src="/__arcade__/real-play.js" data-arcade-game="tidewater"></script>'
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
    assert b'data-arcade-game="a&quot;&gt;b"' in page_hook.inject(types.SimpleNamespace(slug='a">b'), b"<head>")


def test_a_page_over_the_cap_is_served_as_stored(tmp_path):
    path = tmp_path / "index.html"
    path.write_bytes(b"<head></head>" + b"x" * 100)
    assert Pages(maxPageBytes=50).hooked(GAME, str(path)) is None
    assert Pages().hooked(GAME, str(path)).body.startswith(b"<head>" + TAG)
    assert Pages().hooked(GAME, str(tmp_path / "missing")) is None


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
    assert request(games, "POST", RPS, SCRIPT, b"")[0].status == 405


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
    assert request(games, "GET", RPS, "/__arcade__/other")[0].status == 404
