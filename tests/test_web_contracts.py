# @author Daniel McCoy Stephenson
"""arcade.web's ports: each stand-in and its production adapter pass the same
tests, and the areas use nothing but the port."""

import datetime
import json
import os

import pytest

from arcade import pygbag, walks
from arcade.remote import Remote
from arcade.web import ports
from arcade.web.adapters import RandomChooser, RemotePosters, SystemClock
from test_server import DOMAIN, request, upload
from test_server import arcade  # noqa: F401  (the running-server fixture)
from web_fakes import FakeChooser, FakeClock, FakePosters, FakeRuntime, FakeWalkLog


@pytest.mark.parametrize("clock", [FakeClock(), SystemClock()], ids=["fake", "system"])
def test_a_clock_tells_utc(clock):
    assert isinstance(clock, ports.Clock)
    assert clock.utcNow().utcoffset() == datetime.timedelta(0)


@pytest.mark.parametrize("chooser", [FakeChooser(), RandomChooser()], ids=["fake", "random"])
def test_a_chooser_picks_a_member(chooser):
    assert isinstance(chooser, ports.Chooser)
    assert {chooser.choose(["a", "b"]) for _ in range(20)} <= {"a", "b"}
    assert chooser.choose(["only"]) == "only"


@pytest.mark.parametrize("kind", ["fake", "remote"])
def test_fetched_posters(kind, tmp_path):
    if kind == "remote":
        posters = RemotePosters(Remote(str(tmp_path), enabled=False, start=False))
        path = tmp_path / "posters" / "rps.jpg"
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"jpeg")
    else:
        path = tmp_path / "rps.jpg"
        posters = FakePosters({"rps": str(path)})
    assert isinstance(posters, ports.FetchedPosters)
    assert posters.file("rps") == str(path)
    assert posters.url("rps", []).startswith("fetched/rps.jpg?v=")
    assert posters.file("tidewater") is None
    assert posters.url("tidewater", []) is None


WALK = {"p": [[0, 0, 0]]}


@pytest.mark.parametrize("kind", ["fake", "files"])
def test_a_walk_log_shows_nothing_until_there_are_enough(kind, tmp_path):
    log = FakeWalkLog() if kind == "fake" else walks.Walks(str(tmp_path))
    assert isinstance(log, ports.WalkLog)
    assert log.sample() == []
    log.add(WALK)
    assert log.sample() == []


@pytest.mark.parametrize("kind", ["fake", "copy"])
def test_runtime_files_when_there_is_no_copy(kind):
    runtime = FakeRuntime() if kind == "fake" else pygbag.Runtime("", "https://x")
    assert isinstance(runtime, ports.RuntimeFiles)
    assert not runtime.holds("vtx.js")
    assert runtime.elsewhere("vtx.js") is None
    page = b"https://pygame-web.github.io/cdn/0.9.3/"
    assert runtime.localise(page) == page


# --- the areas, with a port replaced ----------------------------------------


def test_random_asks_the_chooser_for_deployed_games_only(arcade):  # noqa: F811
    upload(arcade)
    arcade.chooser = FakeChooser()
    response, _ = request(arcade, "GET", DOMAIN, "/random")
    assert response.getheader("Location") == "https://tidewater.%s/" % DOMAIN
    assert [[game.slug for game in pool] for pool in arcade.chooser.pools] == [["tidewater"]]


def test_activity_is_cached_until_midnight_by_the_clock(arcade):  # noqa: F811
    arcade.clock = FakeClock()
    response, _ = request(arcade, "GET", DOMAIN, "/api/activity")
    assert response.getheader("Cache-Control") == "public, max-age=600"


def test_a_fetched_poster_is_served_from_where_the_port_says(arcade, tmp_path):  # noqa: F811
    path = tmp_path / "any-name.jpg"
    path.write_bytes(b"jpeg")
    arcade.posters = FakePosters({"tidewater": str(path)})
    response, data = request(arcade, "GET", DOMAIN, "/hall/fetched/tidewater.jpg")
    assert (response.status, data) == (200, b"jpeg")
    assert request(arcade, "GET", DOMAIN, "/hall/fetched/rps.jpg")[0].status == 404


def test_walks_come_from_the_walk_log(arcade):  # noqa: F811
    arcade.walks = FakeWalkLog()
    arcade.walks.kept = [WALK] * walks.K
    _, data = request(arcade, "GET", DOMAIN, "/api/walks/today")
    assert json.loads(data)["walks"] == [WALK] * walks.K


def test_a_runtime_file_comes_from_the_port(arcade, tmp_path):  # noqa: F811
    path = os.path.join(str(tmp_path), "held")
    with open(path, "wb") as handle:
        handle.write(b"runtime")
    arcade.pygbag = FakeRuntime({"a.js": path})
    response, data = request(arcade, "GET", DOMAIN, pygbag.ROUTE + "a.js")
    assert (response.status, data) == (200, b"runtime")
    response, _ = request(arcade, "GET", DOMAIN, pygbag.ROUTE + "b.js")
    assert response.getheader("Location") == "https://elsewhere.example/b.js"
