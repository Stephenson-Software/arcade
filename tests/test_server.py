import datetime
import http.client
import io
import json
import os
import socket
import threading
import time
import zipfile

import pytest

from arcade import __version__ as arcade_version
from arcade import landing
from arcade.server import ISOLATION_HEADERS, Arcade, Config, makeServer
from helpers import (
    ASSETS,
    OTHER_SHA,
    OTHER_TOKEN,
    TOKEN,
    bundleFiles,
    game,
    registryText,
    tarBundle,
    zipBundle,
)

DOMAIN = "play.example.com"
API = DOMAIN
TIDEWATER = "tidewater." + DOMAIN


class Recorder(object):
    def __init__(self):
        self.events = []

    def report(self, name, tags=None):
        self.events.append((name, tags))


@pytest.fixture
def arcade(tmp_path):
    registryPath = tmp_path / "games.yaml"
    registryPath.write_text(
        registryText(
            [
                game("tidewater", aliases=["tidewater.example.org"], canonical="https://example.com/play/tidewater"),
                game("overwinter", token_sha256=OTHER_SHA, added="2026-10-01"),
                game("rps", kind="static", canonical="https://example.com/play/rps"),
                game("pthreads", kind="static", isolation="on"),
            ]
        )
    )
    config = Config(
        domain=DOMAIN,
        dataDirectory=str(tmp_path / "data"),
        registryPath=str(registryPath),
        landingUrl="https://example.com/play",
        maxUploadBytes=1024 * 1024,
        keep=3,
    )
    instance = Arcade(config, reporter=Recorder())
    server = makeServer(instance, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    instance.port = server.server_address[1]
    instance.registryFile = registryPath
    yield instance
    server.shutdown()
    server.server_close()


def request(arcade, method, host, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", arcade.port, timeout=10)
    # A browser's User-Agent unless a test says otherwise: arcade counts a
    # page load as a play only when a person (not a script) made it.
    allHeaders = {"Host": host, "User-Agent": "Mozilla/5.0 (test browser)"}
    allHeaders.update(headers or {})
    connection.request(method, path, body=body, headers=allHeaders)
    response = connection.getresponse()
    data = response.read()
    connection.close()
    return response, data


def upload(arcade, slug="tidewater", version="1.0.0", token=TOKEN, body=None, query=""):
    body = tarBundle(bundleFiles(version)) if body is None else body
    headers = {"Content-Type": "application/x-tar"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    return request(arcade, "PUT", API, "/api/games/%s/versions/%s%s" % (slug, version, query), body, headers)


def waitFor(check, seconds=5.0):
    """Call check() until it returns something truthy or seconds pass, and
    return its last result. A play is counted after the page's response is
    sent, on the server's thread, so nothing orders it before a later request
    on a new connection: a test that reads a count waits for it to land."""
    deadline = time.time() + seconds
    while True:
        result = check()
        if result or time.time() >= deadline:
            return result
        time.sleep(0.02)


def plays(arcade, expect, slug="tidewater"):
    """The game's play count from the API, once it has reached expect (or
    whatever it is when waitFor gives up, so the assertion shows it)."""
    seen = []

    def reached():
        seen.append(json.loads(request(arcade, "GET", API, "/api/games/" + slug)[1])["plays"])
        return seen[-1] == expect

    waitFor(reached)
    return seen[-1]


def assertIsolated(response):
    for name, value in ISOLATION_HEADERS:
        assert response.getheader(name) == value, name


def test_health_on_any_host(arcade):
    response, data = request(arcade, "GET", "localhost:8080", "/healthz")
    assert (response.status, data) == (200, b"ok\n")


def test_the_api_host_reports_the_running_version(arcade):
    for method in ("GET", "HEAD"):
        response, data = request(arcade, method, API, "/version.json")
        assert response.status == 200
        assert response.getheader("Content-Type") == "application/json"
        assert response.getheader("Cache-Control") == "no-store"
        if method == "GET":
            assert json.loads(data) == {"version": arcade_version}
        else:
            assert data == b""


def test_version_json_on_a_game_host_belongs_to_the_game(arcade):
    site = dict(_site("0.1"), **{"version.json": b'{"game": "rps"}'})
    assert upload(arcade, slug="rps", version="0.1", body=tarBundle(site))[0].status == 201
    response, data = request(arcade, "GET", "rps." + DOMAIN, "/version.json")
    assert (response.status, data) == (200, b'{"game": "rps"}')
    upload(arcade)
    for host in (TIDEWATER, "tidewater.example.org", "nope." + DOMAIN, "localhost"):
        assert request(arcade, "GET", host, "/version.json")[0].status == 404, host


def test_the_api_host_serves_robots_txt_allowing_all(arcade):
    for method in ("GET", "HEAD"):
        response, data = request(arcade, method, API, "/robots.txt")
        assert response.status == 200
        assert response.getheader("Content-Type") == "text/plain; charset=utf-8"
        assert data == (b"User-agent: *\nAllow: /\n" if method == "GET" else b"")


def test_robots_txt_on_a_game_host_belongs_to_the_game(arcade):
    site = dict(_site("0.1"), **{"robots.txt": b"User-agent: *\nDisallow: /secret\n"})
    assert upload(arcade, slug="rps", version="0.1", body=tarBundle(site))[0].status == 201
    response, data = request(arcade, "GET", "rps." + DOMAIN, "/robots.txt")
    assert (response.status, data) == (200, b"User-agent: *\nDisallow: /secret\n")
    upload(arcade)
    for host in (TIDEWATER, "tidewater.example.org", "nope." + DOMAIN, "localhost"):
        assert request(arcade, "GET", host, "/robots.txt")[0].status == 404, host


def test_the_api_host_serves_the_share_image(arcade):
    with open(landing.OG_IMAGE_FILE, "rb") as handle:
        expected = handle.read()
    for method in ("GET", "HEAD"):
        response, data = request(arcade, method, API, "/og.png")
        assert response.status == 200
        assert response.getheader("Content-Type") == "image/png"
        assert response.getheader("Content-Length") == str(len(expected))
        assert data == (expected if method == "GET" else b"")


def test_og_png_on_a_game_host_belongs_to_the_game(arcade):
    site = dict(_site("0.1"), **{"og.png": b"the game's own card"})
    assert upload(arcade, slug="rps", version="0.1", body=tarBundle(site))[0].status == 201
    response, data = request(arcade, "GET", "rps." + DOMAIN, "/og.png")
    assert (response.status, data) == (200, b"the game's own card")
    upload(arcade)
    for host in (TIDEWATER, "tidewater.example.org", "nope." + DOMAIN, "localhost"):
        assert request(arcade, "GET", host, "/og.png")[0].status == 404, host


def test_unknown_hosts_are_404_and_still_isolated(arcade):
    for host in ("example.com", "nope." + DOMAIN, "a.b." + DOMAIN, ""):
        response, _ = request(arcade, "GET", host, "/")
        assert response.status == 404
        assertIsolated(response)


def test_the_api_host_serves_a_landing_page_listing_every_game(arcade):
    upload(arcade, "tidewater", "1.0.0")
    response, data = request(arcade, "GET", API, "/")
    assert response.status == 200
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    page = data.decode("utf-8")
    # A deployed game is linked at its own host; one with nothing deployed is listed, unlinked.
    assert '<a href="https://tidewater.%s/" data-play="tidewater">' % DOMAIN in page
    for slug in ("overwinter", "rps", "pthreads"):
        assert "https://%s.%s/" % (slug, DOMAIN) not in page
    assert page.count("<li data-slug=") == 4
    assert "Coming soon" in page
    assert '<a class="browse" href="https://example.com/play">Browse all games' in page
    assert response.getheader("Cache-Control") == "public, max-age=60"
    assert "default-src 'none'" in response.getheader("Content-Security-Policy")


def test_the_landing_page_makes_no_external_requests(arcade):
    _, data = request(arcade, "GET", API, "/index.html")
    page = data.decode("utf-8")
    # One inline script (allowed by its hash) and a JSON data block; nothing fetched.
    assert "<script src" not in page and page.count("<script") == 2
    assert "<img" not in page
    assert 'rel="stylesheet"' not in page
    assert "@import" not in page and "url(" not in page
    # Phone-friendly, and both colour schemes.
    assert 'name="viewport"' in page
    assert "prefers-color-scheme: dark" in page


def test_the_landing_page_follows_the_registry(arcade):
    arcade.registryFile.write_text(registryText([game("tidewater"), game("newgame")]))
    os.utime(str(arcade.registryFile), ns=(10**18, 10**18))
    arcade.registry.refresh()
    _, data = request(arcade, "GET", API, "/")
    assert data.decode("utf-8").count("<li data-slug=") == 2


def test_head_on_the_landing_page_has_no_body(arcade):
    response, data = request(arcade, "HEAD", API, "/")
    assert response.status == 200
    assert data == b""


def test_redirect_mode_keeps_the_old_302(arcade):
    arcade.config.landingMode = "redirect"
    response, _ = request(arcade, "GET", API, "/")
    assert response.status == 302
    assert response.getheader("Location") == "https://example.com/play"


def test_landing_mode_is_validated():
    with pytest.raises(ValueError):
        Config("d", "/tmp", "/tmp/r", "https://x", landingMode="iframe")
    assert Config.fromEnvironment({}).landingMode == "page"
    assert Config.fromEnvironment({"ARCADE_LANDING_MODE": "Redirect"}).landingMode == "redirect"


def test_a_registered_game_before_any_deploy(arcade):
    response, data = request(arcade, "GET", TIDEWATER, "/")
    assert response.status == 404
    assert b"not been deployed" in data


def test_upload_then_play(arcade):
    response, data = upload(arcade)
    assert response.status == 201, data
    described = json.loads(data)
    assert described["current"] == "1.0.0"
    assert described["url"] == "https://tidewater.play.example.com/"

    for path in ("/", "/play", "/play/", "/index.html"):
        response, data = request(arcade, "GET", TIDEWATER, path)
        assert response.status == 200
        assert response.getheader("Content-Type") == "text/html; charset=utf-8"
        assert b"v1.0.0" in data
        assertIsolated(response)

    response, data = request(arcade, "GET", TIDEWATER, "/web/game.zip")
    assert (response.status, response.getheader("Content-Type")) == (200, "application/zip")
    assert data == bundleFiles("1.0.0")["game.zip"]
    response, data = request(arcade, "GET", TIDEWATER, "/web/version.txt")
    assert data == b"1.0.0\n"

    response, data = request(arcade, "GET", TIDEWATER, "/tak/boot.js")
    assert response.status == 200
    assert response.getheader("Content-Type") == "text/javascript"
    assert data == ASSETS["boot.js"]
    response, _ = request(arcade, "GET", TIDEWATER, "/tak/client.css")
    assert response.getheader("Content-Type") == "text/css"

    for path in ("/tak/", "/tak/../web/game.zip", "/tak/x/boot.js", "/tak/missing.js", "/web/", "/web/index.html", "/secret", "/healthz/x"):
        response, _ = request(arcade, "GET", TIDEWATER, path)
        assert response.status == 404, path
        assertIsolated(response)


def test_an_alias_serves_the_same_game(arcade):
    upload(arcade)
    response, data = request(arcade, "GET", "Tidewater.Example.org:443", "/")
    assert response.status == 200
    assert b"v1.0.0" in data


def test_index_loads_are_reported_per_slug(arcade):
    upload(arcade)
    request(arcade, "GET", TIDEWATER, "/")
    request(arcade, "HEAD", TIDEWATER, "/")
    request(arcade, "GET", TIDEWATER, "/web/game.zip")
    # Reported after the page is sent, on the server's thread, like a play.
    assert waitFor(lambda: arcade.reporter.events) == [("page-served", {"slug": "tidewater"})]


def test_etag_revalidation_and_head(arcade):
    upload(arcade)
    response, data = request(arcade, "GET", TIDEWATER, "/web/game.zip")
    etag = response.getheader("ETag")
    assert response.getheader("Cache-Control") == "no-cache"
    response, data = request(arcade, "GET", TIDEWATER, "/web/game.zip", headers={"If-None-Match": etag})
    assert (response.status, data) == (304, b"")
    response, data = request(arcade, "HEAD", TIDEWATER, "/")
    assert response.status == 200 and data == b""
    assert int(response.getheader("Content-Length")) > 0
    upload(arcade, version="1.1.0")
    response, _ = request(arcade, "GET", TIDEWATER, "/web/game.zip", headers={"If-None-Match": etag})
    assert response.status == 200


def test_kit_assets_are_revalidated_by_etag(arcade):
    upload(arcade)
    response, _ = request(arcade, "GET", TIDEWATER, "/tak/boot.js")
    etag = response.getheader("ETag")
    assert etag == '"1.0.0-boot.js"'
    assert response.getheader("Cache-Control") == "no-cache"
    response, data = request(arcade, "GET", TIDEWATER, "/tak/boot.js", headers={"If-None-Match": etag})
    assert (response.status, data) == (304, b"")
    assert (response.getheader("ETag"), response.getheader("Cache-Control")) == (etag, "no-cache")
    assertIsolated(response)
    response, data = request(arcade, "HEAD", TIDEWATER, "/tak/boot.js")
    assert response.status == 200 and data == b""
    assert int(response.getheader("Content-Length")) == len(ASSETS["boot.js"])
    # A new version's assets carry a new tag, so the old one no longer matches.
    upload(arcade, version="1.1.0")
    response, data = request(arcade, "GET", TIDEWATER, "/tak/boot.js", headers={"If-None-Match": etag})
    assert (response.status, data) == (200, ASSETS["boot.js"])
    assert response.getheader("ETag") == '"1.1.0-boot.js"'


def test_games_are_read_only(arcade):
    response, _ = request(arcade, "PUT", TIDEWATER, "/", b"x")
    assert response.status == 405


@pytest.mark.parametrize(
    "token, status",
    [(None, 401), ("", 401), ("wrong", 403), (OTHER_TOKEN, 403)],
)
def test_upload_needs_that_games_token(arcade, token, status):
    response, _ = upload(arcade, token=token)
    assert response.status == status
    assert arcade.store.current("tidewater") is None


def test_unknown_slug_looks_like_a_wrong_token(arcade):
    response, _ = upload(arcade, slug="nonexistent")
    assert response.status == 403


def test_each_token_deploys_only_its_own_game(arcade):
    response, _ = upload(arcade, slug="overwinter", token=OTHER_TOKEN)
    assert response.status == 201


def test_upload_validation_errors(arcade):
    response, data = upload(arcade, version="2.0.0", body=tarBundle(bundleFiles("1.0.0")))
    assert response.status == 400 and b"version.txt says" in data
    response, data = upload(arcade, version="..", body=b"x")
    assert response.status in (400, 404)
    response, data = upload(arcade, version="bad%20version", body=b"x")
    assert response.status == 400
    response, data = upload(arcade, body=b"not an archive")
    assert response.status == 400
    assert arcade.store.current("tidewater") is None


def test_a_damaged_upload_gets_a_400_and_the_live_version_stays(arcade):
    assert upload(arcade, version="1.0.0")[0].status == 201
    files = bundleFiles("2.0.0")
    cutOff = tarBundle(files, compression="gz")
    altered = bytearray(zipBundle(files))
    altered[altered.index(files["index.html"])] ^= 1
    for body in (cutOff[: len(cutOff) // 2], bytes(altered)):
        response, data = upload(arcade, version="2.0.0", body=body)
        assert response.status == 400
        assert "could not be read" in json.loads(data)["error"]
    assert arcade.store.current("tidewater") == "1.0.0"
    assert arcade.store.versions("tidewater") == ["1.0.0"]


def _gameZipWithBadStream():
    assets = {"src/tak/web/assets/" + name: data for name, data in ASSETS.items()}
    stored = zipBundle(assets, zipfile.ZIP_DEFLATED)
    first = zipfile.ZipFile(io.BytesIO(stored)).infolist()[0]
    damaged = bytearray(stored)
    damaged[first.header_offset + 30 + len(first.filename)] = 0xFF  # a reserved deflate block type
    return bytes(damaged)


def test_a_game_zip_with_a_damaged_asset_gets_a_400_and_the_live_version_stays(arcade):
    assert upload(arcade, version="1.0.0")[0].status == 201
    files = dict(bundleFiles("2.0.0"), **{"game.zip": _gameZipWithBadStream()})
    response, data = upload(arcade, version="2.0.0", body=tarBundle(files))
    assert response.status == 400
    assert "game.zip is damaged" in json.loads(data)["error"]
    assert arcade.store.current("tidewater") == "1.0.0"
    assert arcade.store.versions("tidewater") == ["1.0.0"]


def test_a_stored_game_zip_with_a_damaged_asset_gets_an_isolated_404(arcade):
    assert upload(arcade, version="1.0.0")[0].status == 201
    with open(arcade.store.filePath("tidewater", "1.0.0", "game.zip"), "wb") as stored:
        stored.write(_gameZipWithBadStream())
    response, data = request(arcade, "GET", TIDEWATER, "/tak/boot.js")
    assert (response.status, data) == (404, b"Not found\n")
    assertIsolated(response)


def _raw(arcade, head):
    import socket

    sock = socket.create_connection(("127.0.0.1", arcade.port), timeout=10)
    sock.sendall(head)
    reply = sock.recv(4096)
    sock.close()
    return reply


def test_upload_size_cap(arcade):
    # Refused from the declared length alone, before the body is read: only
    # the headers are sent, as a client streaming a huge upload would have.
    reply = _raw(
        arcade,
        b"PUT /api/games/tidewater/versions/1 HTTP/1.1\r\nHost: %s\r\n"
        b"Authorization: Bearer %s\r\nContent-Length: %d\r\n\r\n"
        % (API.encode(), TOKEN.encode(), 1024 * 1024 + 1),
    )
    assert reply.startswith(b"HTTP/1.1 413")


def test_upload_needs_a_content_length(arcade):
    reply = _raw(
        arcade,
        b"PUT /api/games/tidewater/versions/1 HTTP/1.1\r\nHost: %s\r\n"
        b"Authorization: Bearer %s\r\nConnection: close\r\n\r\n" % (API.encode(), TOKEN.encode()),
    )
    assert reply.startswith(b"HTTP/1.1 411")


def _untilClosed(arcade, head):
    # Every byte the server sends before it closes the connection. A server
    # that keeps it open, or waits for more of the body, fails on the timeout.
    received = b""
    with socket.create_connection(("127.0.0.1", arcade.port), timeout=10) as sock:
        sock.sendall(head)
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                return received
            received += chunk


@pytest.mark.parametrize("length", [b"-1", b"nope"])
def test_upload_with_an_unusable_content_length_gets_a_411_and_a_closed_connection(arcade, length):
    reply = _untilClosed(
        arcade,
        b"PUT /api/games/tidewater/versions/1 HTTP/1.1\r\nHost: %s\r\n"
        b"Authorization: Bearer %s\r\nContent-Length: %s\r\n\r\n" % (API.encode(), TOKEN.encode(), length),
    )
    assert reply.startswith(b"HTTP/1.1 411")
    assert reply.count(b"HTTP/1.1 ") == 1


@pytest.mark.parametrize("length", [b"-1", b"nope"])
def test_refused_token_with_an_unusable_content_length_closes_the_connection(arcade, length):
    reply = _untilClosed(
        arcade,
        b"PUT /api/games/tidewater/versions/1 HTTP/1.1\r\nHost: %s\r\n"
        b"Content-Length: %s\r\n\r\n" % (API.encode(), length),
    )
    assert reply.startswith(b"HTTP/1.1 401")


@pytest.mark.parametrize("length", [b"-1", b"nope"])
def test_rollback_with_an_unusable_content_length_gets_a_400_and_a_closed_connection(arcade, length):
    reply = _untilClosed(
        arcade,
        b"POST /api/games/tidewater/current HTTP/1.1\r\nHost: %s\r\n"
        b"Authorization: Bearer %s\r\nContent-Length: %s\r\n\r\n" % (API.encode(), TOKEN.encode(), length),
    )
    assert reply.startswith(b"HTTP/1.1 400")


def test_versions_are_immutable_over_http(arcade):
    assert upload(arcade)[0].status == 201
    response, _ = upload(arcade)
    assert response.status == 409


def test_activate_false_and_rollback(arcade):
    upload(arcade, version="1.0.0")
    upload(arcade, version="2.0.0", query="?activate=false")
    assert request(arcade, "GET", TIDEWATER, "/web/version.txt")[1] == b"1.0.0\n"

    def rollback(body, token=TOKEN):
        return request(
            arcade, "POST", API, "/api/games/tidewater/current", body,
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )

    response, data = rollback(json.dumps({"version": "2.0.0"}))
    assert response.status == 200 and json.loads(data)["current"] == "2.0.0"
    assert request(arcade, "GET", TIDEWATER, "/web/version.txt")[1] == b"2.0.0\n"
    assert rollback(json.dumps({"version": "9"}))[0].status == 404
    assert rollback("not json")[0].status == 400
    assert rollback(json.dumps({"version": 3}))[0].status == 400
    assert rollback(json.dumps({"version": "1.0.0"}), token="wrong")[0].status == 403


def test_describe_endpoints(arcade):
    upload(arcade)
    response, data = request(arcade, "GET", API, "/api/games/tidewater")
    described = json.loads(data)
    assert described["versions"] == ["1.0.0"]
    assert described["aliases"] == ["tidewater.example.org"]
    assert "token_sha256" not in data.decode() and "tokenSha256" not in data.decode()
    response, data = request(arcade, "GET", API, "/api/games")
    assert [g["slug"] for g in json.loads(data)["games"]] == ["overwinter", "pthreads", "rps", "tidewater"]
    assert request(arcade, "GET", API, "/api/games/nope")[0].status == 404
    assert request(arcade, "GET", API, "/api/other")[0].status == 404


def test_activity_publishes_only_a_coarse_level_over_seven_complete_days(arcade):
    from arcade import activity

    today = datetime.datetime.now(datetime.timezone.utc).date()
    yesterday = today - datetime.timedelta(days=1)
    for _ in range(9):
        arcade.store.addPlay("tidewater", today=yesterday)
    for _ in range(30):
        arcade.store.addPlay("overwinter", today=yesterday)
    for _ in range(500):
        arcade.store.addPlay("rps", today=today)  # today is never counted
    response, data = request(arcade, "GET", API, "/api/activity")
    assert response.status == 200
    assert response.getheader("Access-Control-Allow-Origin") == "*"
    cache = response.getheader("Cache-Control")
    assert cache.startswith("public, max-age=") and 0 < int(cache.split("=")[1]) <= 3600
    doc = json.loads(data)
    assert doc == {
        "window_days": 7,
        "k": 10,
        "levels": {"overwinter": 2, "pthreads": 0, "rps": 0, "tidewater": 0},  # 9 < k: nothing shown
    }
    text = data.decode()
    assert "plays" not in text and str(yesterday) not in text and str(today) not in text
    assert [activity.level(n) for n in (0, 9, 10, 24, 25, 99, 100, 399, 400, 10 ** 6)] == [0, 0, 1, 1, 2, 2, 3, 3, 4, 4]
    # Only on the API host: on a game's host the path is the game's.
    assert b'"levels"' not in request(arcade, "GET", TIDEWATER, "/api/activity")[1]


def test_activity_answers_once_on_a_kept_alive_connection(arcade):
    # One response per request. A raw socket, because http.client reads ahead and
    # would silently drop a stray second response on the same connection.
    with socket.create_connection(("127.0.0.1", arcade.port), timeout=10) as sock:
        sock.sendall(
            b"GET /api/activity HTTP/1.1\r\nHost: " + API.encode() + b"\r\n\r\n"
            b"GET /version.json HTTP/1.1\r\nHost: " + API.encode() + b"\r\nConnection: close\r\n\r\n"
        )
        received = b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            received += chunk
    statuses = [line.rstrip(b"\r") for line in received.split(b"\n") if line.startswith(b"HTTP/1.1 ")]
    assert statuses == [b"HTTP/1.1 200 OK", b"HTTP/1.1 200 OK"]
    assert received.endswith(json.dumps({"version": arcade_version}).encode("utf-8"))


def test_activity_may_be_cached_until_midnight_utc_at_most():
    from arcade import activity

    utc = datetime.timezone.utc
    assert activity.maxAge(datetime.datetime(2026, 10, 30, 12, 0, tzinfo=utc)) == 3600
    assert activity.maxAge(datetime.datetime(2026, 10, 30, 23, 50, tzinfo=utc)) == 600
    assert activity.maxAge(datetime.datetime(2026, 10, 30, 23, 59, 59, 900000, tzinfo=utc)) == 1


def test_registry_changes_are_picked_up_and_bad_ones_ignored(arcade):
    newGame = "newgame." + DOMAIN
    assert request(arcade, "GET", newGame, "/")[0].status == 404
    # Explicit, distinct mtimes: a coarse filesystem clock must not hide a change.
    stamp = os.stat(str(arcade.registryFile)).st_mtime_ns
    arcade.registryFile.write_text(registryText([game("tidewater"), game("newgame")]))
    os.utime(str(arcade.registryFile), ns=(stamp + 10 ** 9, stamp + 10 ** 9))
    response, data = request(arcade, "GET", newGame, "/")
    assert b"not been deployed" in data
    arcade.registryFile.write_text("games:\n  - slug: broken\n")
    os.utime(str(arcade.registryFile), ns=(stamp + 2 * 10 ** 9, stamp + 2 * 10 ** 9))
    response, data = request(arcade, "GET", newGame, "/")
    assert b"not been deployed" in data


def test_a_registry_file_that_disappears_keeps_the_last_good_one(arcade):
    upload(arcade)
    stamp = os.stat(str(arcade.registryFile)).st_mtime_ns
    arcade.registryFile.unlink()
    response, data = request(arcade, "GET", TIDEWATER, "/web/version.txt")
    assert (response.status, data) == (200, b"1.0.0\n")
    # A file that comes back is read again.
    arcade.registryFile.write_text(registryText([game("tidewater"), game("newgame")]))
    os.utime(str(arcade.registryFile), ns=(stamp + 10 ** 9, stamp + 10 ** 9))
    assert b"not been deployed" in request(arcade, "GET", "newgame." + DOMAIN, "/")[1]


def test_traefik_reads_its_routers_on_the_internal_host_only(arcade):
    response, data = request(arcade, "GET", "arcade:8080", "/traefik/dynamic.json")
    assert response.status == 200
    routersByName = json.loads(data)["http"]["routers"]
    assert routersByName["arcade-tidewater"]["rule"] == "Host(`tidewater.play.example.com`)"
    assert routersByName["arcade-tidewater"]["service"] == "arcade@docker"
    assert "arcade-api" not in routersByName
    assert request(arcade, "GET", "arcade", "/")[0].status == 404
    for host in (API, TIDEWATER, "tidewater.example.org"):
        assert request(arcade, "GET", host, "/traefik/dynamic.json")[0].status == 404


def _site(version):
    return {
        "index.html": ("<html>site %s</html>" % version).encode(),
        "version.txt": (version + "\n").encode(),
        "pkg/game.wasm": b"\0asm",
        "pkg/index.html": b"nested index",
        "rps.apk": b"apk",
        "style.css": b"body{}",
    }


def test_static_game_is_served_as_files_without_isolation(arcade):
    response, data = upload(arcade, slug="rps", version="0.1", body=tarBundle(_site("0.1")))
    assert response.status == 201, data
    assert json.loads(data)["kind"] == "static" and json.loads(data)["isolation"] is False
    host = "rps." + DOMAIN
    response, data = request(arcade, "GET", host, "/")
    tag = b'<script defer src="/__arcade__/real-play.js" data-arcade-game="rps"></script>'
    assert response.status == 200
    assert data.startswith(b"<html><meta ") and data.endswith(tag + b"site 0.1</html>")
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    for name, _ in ISOLATION_HEADERS:
        assert response.getheader(name) is None, name
    response, data = request(arcade, "GET", host, "/pkg/game.wasm")
    assert (response.status, response.getheader("Content-Type"), data) == (200, "application/wasm", b"\0asm")
    assert request(arcade, "GET", host, "/pkg/")[1] == b"nested index"
    assert request(arcade, "GET", host, "/rps.apk")[0].getheader("Content-Type") == "application/octet-stream"
    assert request(arcade, "GET", host, "/style.css")[0].getheader("Content-Type") == "text/css; charset=utf-8"
    for path in ("/missing", "/pkg", "/../version.txt", "/.uploaded", "/pkg/../../x"):
        assert request(arcade, "GET", host, path)[0].status == 404, path
    assert arcade.reporter.events == [("page-served", {"slug": "rps"})]


def test_static_game_with_isolation_on_sends_the_headers(arcade):
    upload(arcade, slug="pthreads", version="1", body=tarBundle(_site("1")))
    assertIsolated(request(arcade, "GET", "pthreads." + DOMAIN, "/")[0])


def test_a_tak_bundle_is_refused_for_a_static_game_and_vice_versa(arcade):
    response, data = upload(arcade, slug="rps", version="1.0.0")  # a tak bundle: no index at top? it has one
    assert response.status == 201  # index.html + version.txt + game.zip is also a valid site
    response, data = upload(arcade, slug="tidewater", version="2", body=tarBundle(_site("2")))
    assert response.status == 400 and b"unexpected file" in data


def test_isolation_is_decided_per_request_on_a_kept_alive_connection(arcade):
    upload(arcade, slug="rps", version="1", body=tarBundle(_site("1")))
    upload(arcade)
    connection = http.client.HTTPConnection("127.0.0.1", arcade.port, timeout=10)
    connection.request("GET", "/", headers={"Host": "rps." + DOMAIN})
    first = connection.getresponse()
    first.read()
    assert first.getheader("Cross-Origin-Embedder-Policy") is None
    connection.request("GET", "/", headers={"Host": TIDEWATER})
    second = connection.getresponse()
    second.read()
    assertIsolated(second)
    # Requests that never reach a game must not inherit the static game's
    # choice either: the API host and an unknown host, each straight after it.
    for host, path in ((API, "/api/games"), ("nope." + DOMAIN, "/")):
        connection.request("GET", "/", headers={"Host": "rps." + DOMAIN})
        connection.getresponse().read()
        connection.request("GET", path, headers={"Host": host})
        response = connection.getresponse()
        response.read()
        assertIsolated(response)
    connection.close()


def test_a_version_named_current_is_refused_and_cannot_break_the_api(arcade):
    response, data = upload(arcade, version="current", body=tarBundle(bundleFiles("current")))
    assert response.status == 400, data
    assert upload(arcade)[0].status == 201
    response, data = request(arcade, "GET", API, "/api/games")
    assert response.status == 200
    assert request(arcade, "GET", TIDEWATER, "/")[0].status == 200


def test_bad_static_trees_get_a_400_not_a_dropped_connection(arcade):
    for extra in ({".uploaded": b"0"}, {"a": b"file", "a/b": b"nested under a file"}):
        files = _site("9")
        files.update(extra)
        response, data = upload(arcade, slug="rps", version="9", body=tarBundle(files))
        assert response.status == 400, (extra, data)
    assert arcade.store.versions("rps") == []


def test_odd_file_names_are_served_with_a_safe_etag(arcade):
    files = _site("1")
    files['we"ird name.txt'] = b"q"
    files["café-☃.txt"] = b"u"
    assert upload(arcade, slug="rps", version="1", body=tarBundle(files))[0].status == 201
    for path in ('/we%22ird%20name.txt', "/caf%C3%A9-%E2%98%83.txt"):
        response, data = request(arcade, "GET", "rps." + DOMAIN, path)
        assert response.status == 200, path
        etag = response.getheader("ETag")
        assert etag.startswith('"') and etag.endswith('"') and '"' not in etag[1:-1]


def test_page_loads_are_counted_bots_are_not_and_the_api_shares_counts(arcade):
    upload(arcade)
    request(arcade, "GET", TIDEWATER, "/", headers={"User-Agent": "Mozilla/5.0 (iPhone) Safari"})
    request(arcade, "GET", TIDEWATER, "/play", headers={"User-Agent": "Mozilla/5.0"})
    request(arcade, "HEAD", TIDEWATER, "/")
    request(arcade, "GET", TIDEWATER, "/web/game.zip")
    for bot in ("Googlebot/2.1", "facebookexternalhit/1.1", "curl/8.5", "Discordbot/2.0", ""):
        request(arcade, "GET", TIDEWATER, "/", headers={"User-Agent": bot})
    assert plays(arcade, 2) == 2
    response, data = request(arcade, "GET", API, "/api/games/tidewater")
    assert json.loads(data)["plays"] == 2
    assert response.getheader("Access-Control-Allow-Origin") == "*"
    response, data = request(arcade, "GET", API, "/api/games")
    assert {g["slug"]: g["plays"] for g in json.loads(data)["games"]}["tidewater"] == 2
    assert response.getheader("Access-Control-Allow-Origin") == "*"
    # Writes are not opened to other origins.
    response, _ = upload(arcade, version="9.9.9")
    assert response.getheader("Access-Control-Allow-Origin") is None


def test_game_documents_may_be_embedded_by_other_origins():
    # The portal frames games; a cross-origin-isolated parent needs the child's
    # CORP to allow it. Isolation itself (COOP/COEP) is unchanged.
    assert ("Cross-Origin-Resource-Policy", "cross-origin") in ISOLATION_HEADERS
    assert ("Cross-Origin-Embedder-Policy", "require-corp") in ISOLATION_HEADERS


def test_the_traefik_middlewares_are_configurable(tmp_path):
    registryPath = tmp_path / "games.yaml"
    registryPath.write_text(registryText([game("tidewater")]))
    config = Config.fromEnvironment({
        "ARCADE_DOMAIN": DOMAIN, "ARCADE_DATA": str(tmp_path / "d"), "ARCADE_REGISTRY": str(registryPath),
        "ARCADE_TRAEFIK_MIDDLEWARES": "game-headers@file, rate-limit@file",
    })
    instance = Arcade(config)
    server = makeServer(instance, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    instance.port = server.server_address[1]
    try:
        _, data = request(instance, "GET", "arcade", "/traefik/dynamic.json")
        assert json.loads(data)["http"]["routers"]["arcade-tidewater"]["middlewares"] == ["game-headers@file", "rate-limit@file"]
    finally:
        server.shutdown()
        server.server_close()
    assert Config.fromEnvironment({}).traefikMiddlewares == ("secure-headers@file",)



def test_a_game_with_a_canonical_page_names_it_on_html_only(arcade):
    link = '<https://example.com/play/rps>; rel="canonical"'
    upload(arcade, slug="rps", version="1", body=tarBundle(_site("1")))
    host = "rps." + DOMAIN
    assert request(arcade, "GET", host, "/")[0].getheader("Link") == link
    assert request(arcade, "HEAD", host, "/")[0].getheader("Link") == link
    assert request(arcade, "GET", host, "/pkg/")[0].getheader("Link") == link
    assert request(arcade, "GET", host, "/style.css")[0].getheader("Link") is None
    assert request(arcade, "GET", host, "/missing")[0].getheader("Link") is None


def test_a_tak_game_and_its_alias_send_the_canonical_link(arcade):
    link = '<https://example.com/play/tidewater>; rel="canonical"'
    upload(arcade)
    assert request(arcade, "GET", TIDEWATER, "/")[0].getheader("Link") == link
    assert request(arcade, "GET", "tidewater.example.org", "/")[0].getheader("Link") == link
    assert request(arcade, "GET", TIDEWATER, "/version.txt")[0].getheader("Link") is None
    assert request(arcade, "GET", TIDEWATER, "/tak/boot.js")[0].getheader("Link") is None


def test_no_canonical_means_no_link_even_on_a_reused_connection(arcade):
    upload(arcade, slug="rps", version="1", body=tarBundle(_site("1")))
    upload(arcade, slug="pthreads", version="1", body=tarBundle(_site("1")))
    connection = http.client.HTTPConnection("127.0.0.1", arcade.port, timeout=10)
    connection.request("GET", "/", headers={"Host": "rps." + DOMAIN})
    first = connection.getresponse()
    first.read()
    assert first.getheader("Link") is not None
    # The API host is not a game, so only the per-request reset clears it.
    connection.request("GET", "/", headers={"Host": API})
    second = connection.getresponse()
    second.read()
    connection.request("GET", "/", headers={"Host": "pthreads." + DOMAIN})
    third = connection.getresponse()
    third.read()
    connection.close()
    assert second.getheader("Link") is None
    assert third.getheader("Link") is None


def test_the_environment_defaults_are_the_documented_ones():
    config = Config.fromEnvironment({})
    assert config.domain == "play.danielstephenson.dev"
    assert config.dataDirectory == "/data"
    assert config.registryPath == "/config/games.yaml"
    assert config.landingUrl == "https://danielstephenson.dev/play"
    assert config.landingMode == "page"
    assert config.maxUploadBytes == 64 * 1024 * 1024
    assert config.keep == 5
    assert config.internalHost == "arcade"
    assert config.traefikService == "arcade@docker"


def test_every_setting_is_read_from_the_environment():
    config = Config.fromEnvironment(
        {
            "ARCADE_DOMAIN": "Play.Example.com.",
            "ARCADE_DATA": "/srv/arcade",
            "ARCADE_REGISTRY": "/etc/games.yaml",
            "ARCADE_LANDING_URL": "https://example.com/games",
            "ARCADE_LANDING_MODE": "redirect",
            "ARCADE_MAX_UPLOAD_BYTES": "1000",
            "ARCADE_KEEP_VERSIONS": "2",
            "ARCADE_INTERNAL_HOST": "Arcade-Internal",
            "ARCADE_TRAEFIK_SERVICE": "arcade@file",
        }
    )
    # The domain and the internal host are compared with a lowercased Host.
    assert config.domain == "play.example.com"
    assert config.internalHost == "arcade-internal"
    assert config.dataDirectory == "/srv/arcade"
    assert config.registryPath == "/etc/games.yaml"
    assert config.landingUrl == "https://example.com/games"
    assert config.landingMode == "redirect"
    assert config.maxUploadBytes == 1000
    assert config.keep == 2
    assert config.traefikService == "arcade@file"


def _rollback(arcade, body, headers):
    allHeaders = {"Content-Type": "application/json"}
    allHeaders.update(headers)
    return request(arcade, "POST", API, "/api/games/tidewater/current", body, allHeaders)


def test_rollback_needs_a_token(arcade):
    upload(arcade)
    response, data = _rollback(arcade, json.dumps({"version": "1.0.0"}), {})
    assert response.status == 401 and b"Bearer" in data
    assert _rollback(arcade, json.dumps({"version": "1.0.0"}), {"Authorization": "Bearer "})[0].status == 401


def test_rollback_of_an_unknown_slug_looks_like_a_wrong_token(arcade):
    body = json.dumps({"version": "1.0.0"})
    response, data = request(
        arcade, "POST", API, "/api/games/nonexistent/current", body, {"Authorization": "Bearer " + TOKEN}
    )
    assert response.status == 403
    assert json.loads(data)["error"] == "this token cannot deploy that game"


def test_a_rollback_body_nested_too_deeply_to_parse_gets_a_400(arcade):
    response, data = _rollback(arcade, b"[" * 4000, {"Authorization": "Bearer " + TOKEN})
    assert response.status == 400 and b"version" in data


def test_a_rollback_body_over_4_kib_is_refused(arcade):
    upload(arcade, version="1.0.0")
    upload(arcade, version="2.0.0", query="?activate=false")
    body = json.dumps({"version": "2.0.0", "padding": "x" * 4096})
    response, _ = _rollback(arcade, body, {"Authorization": "Bearer " + TOKEN})
    assert response.status == 413
    assert arcade.store.current("tidewater") == "1.0.0"


def test_an_empty_rollback_body_is_a_400(arcade):
    upload(arcade)
    response, data = _rollback(arcade, b"", {"Authorization": "Bearer " + TOKEN})
    assert response.status == 400
    assert json.loads(data)["error"] == 'expected a JSON body {"version": "<version>"}'


def test_only_public_reads_are_readable_cross_origin(arcade):
    response, _ = upload(arcade)
    assert response.status == 201
    assert response.getheader("Access-Control-Allow-Origin") is None
    assert upload(arcade, token="wrong")[0].getheader("Access-Control-Allow-Origin") is None
    for path in ("/api/games", "/api/games/tidewater"):
        assert request(arcade, "GET", API, path)[0].getheader("Access-Control-Allow-Origin") == "*"
    # An unknown slug and an unknown API path are errors, not public reads.
    assert request(arcade, "GET", API, "/api/games/nope")[0].getheader("Access-Control-Allow-Origin") is None
    assert request(arcade, "GET", API, "/api/other")[0].getheader("Access-Control-Allow-Origin") is None
    assert request(arcade, "GET", API, "/version.json")[0].getheader("Access-Control-Allow-Origin") is None


def test_api_errors_carry_the_isolation_headers(arcade):
    responses = [
        upload(arcade, token=None)[0],
        upload(arcade, token="wrong")[0],
        upload(arcade, body=b"not an archive")[0],
        request(arcade, "GET", API, "/api/games/nope")[0],
        request(arcade, "POST", API, "/api/games/tidewater/versions/1", b"")[0],
    ]
    assert [response.status for response in responses] == [401, 403, 400, 404, 404]
    for response in responses:
        assertIsolated(response)


def test_games_report_when_they_joined_the_arcade(arcade):
    games = {g["slug"]: g for g in json.loads(request(arcade, "GET", API, "/api/games")[1])["games"]}
    # The registry's added: day wins; nothing uploaded and no added: is unknown.
    assert games["overwinter"]["added"] == "2026-10-01T00:00:00Z"
    assert games["tidewater"]["added"] is None
    before = time.time()
    upload(arcade)
    added = json.loads(request(arcade, "GET", API, "/api/games/tidewater")[1])["added"]
    # The first upload, to the second, in UTC.
    moment = datetime.datetime.strptime(added, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    assert before - 1 <= moment.timestamp() <= time.time() + 1


def _members(data):
    import io
    import tarfile

    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        return {member.name: archive.extractfile(member).read() for member in archive.getmembers()}


def test_a_static_games_bundle_can_be_downloaded_as_uploaded(arcade):
    upload(arcade, slug="rps", version="0.1", body=tarBundle(_site("0.1")))
    # A gzip request may make arcade write a .gz sibling, which the bundle leaves out.
    request(arcade, "GET", "rps." + DOMAIN, "/style.css", headers={"Accept-Encoding": "gzip"})
    response, data = request(arcade, "GET", API, "/api/games/rps/bundle")
    assert response.status == 200, data
    assert response.getheader("Content-Type") == "application/x-tar"
    assert response.getheader("X-Arcade-Version") == "0.1"
    assert response.getheader("Access-Control-Allow-Origin") == "*"
    assert _members(data) == _site("0.1")
    assert arcade.reporter.events == []   # a download is not a play


def test_a_tak_games_bundle_is_its_three_files(arcade):
    upload(arcade)
    response, data = request(arcade, "GET", API, "/api/games/tidewater/bundle")
    assert response.status == 200
    assert sorted(_members(data)) == ["game.zip", "index.html", "version.txt"]
    assert _members(data) == bundleFiles("1.0.0")


def test_a_bundle_needs_a_deployed_game_and_lives_on_the_api_host_only(arcade):
    assert request(arcade, "GET", API, "/api/games/nope/bundle")[0].status == 404
    response, data = request(arcade, "GET", API, "/api/games/overwinter/bundle")
    assert response.status == 404 and json.loads(data)["error"] == "not deployed yet"
    upload(arcade)
    # On a game's host the path is the game's own.
    assert request(arcade, "GET", TIDEWATER, "/api/games/tidewater/bundle")[0].status == 404
    assert request(arcade, "POST", API, "/api/games/tidewater/bundle")[0].status == 404
    response, data = request(arcade, "HEAD", API, "/api/games/tidewater/bundle")
    assert response.status == 200 and data == b"" and int(response.getheader("Content-Length")) > 0


def test_a_refused_post_does_not_poison_the_next_request_on_a_kept_alive_connection(arcade):
    # A game that beacons to its own origin (Forward One POSTs to /api/river-log)
    # gets a 405 from a game host. Its body must be read before the next request
    # on the same connection, or the proxy's next request (a clip, a tile) is
    # parsed starting at the JSON and answered 501.
    upload(arcade)
    body = b'{"kind":"visit","t":1}'
    for host, method in ((TIDEWATER, "POST"), (TIDEWATER, "PUT"), ("nope." + DOMAIN, "POST")):
        connection = http.client.HTTPConnection("127.0.0.1", arcade.port, timeout=10)
        connection.request(method, "/api/river-log", body=body,
                           headers={"Host": host, "Content-Type": "application/json"})
        refused = connection.getresponse()
        refused.read()
        assert refused.status in (404, 405)
        connection.request("GET", "/", headers={"Host": TIDEWATER})
        after = connection.getresponse()
        after.read()
        assert after.status == 200, (host, method, after.status)
        connection.close()


BROWSER_ACCEPT = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


@pytest.mark.parametrize(
    "host, path, says",
    [
        (API, "/nope", b"There is no page at this address."),
        ("nothing." + DOMAIN, "/", b"No game is served at this address."),
        ("overwinter." + DOMAIN, "/", b"has not been deployed yet."),
    ],
)
def test_a_browser_gets_a_page_with_a_way_back_for_a_missing_address(arcade, host, path, says):
    response, data = request(arcade, "GET", host, path, headers=BROWSER_ACCEPT)
    assert response.status == 404
    assert response.getheader("Content-Type") == "text/html; charset=utf-8"
    assert response.getheader("Content-Security-Policy").startswith("default-src 'none'")
    assert says in data and b"See every game" in data
    assert (b'href="/"' if host == API else b'href="https://%s/"' % DOMAIN.encode()) in data


def test_scripts_and_the_api_keep_their_plain_404s(arcade):
    for path, headers in (("/nope", {}), ("/api/nope", BROWSER_ACCEPT)):
        response, data = request(arcade, "GET", API, path, headers=headers)
        assert response.status == 404
        assert json.loads(data.decode("utf-8")) == {"error": "not found"}
    response, data = request(arcade, "GET", "nothing." + DOMAIN, "/", headers={"Accept": "*/*"})
    assert (response.status, data) == (404, b"No game is served at this address.\n")


def test_an_unwritable_data_volume_is_503(arcade, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("read-only file system")

    monkeypatch.setattr(arcade.store, "add", broken)
    response, data = upload(arcade)
    assert response.status == 503
    assert b"read-only" not in data
