"""The owner's numbers page: the drawing (arcade.dashboard) and the internal
address it is served from (arcade.web.numbers)."""

import datetime
import json

import pytest

from arcade import dashboard
from test_server import API, TIDEWATER, arcade, request, upload  # noqa: F401  (arcade is a fixture)

NOW = datetime.datetime(2026, 12, 31, 9, 5, tzinfo=datetime.timezone.utc)


def day(n):
    return (NOW.date() - datetime.timedelta(days=n)).isoformat()


def plays(days):
    return {"games": {"rps": {"title": "Rock <Paper>", "milestones": ["first-win"], "days": days}}}


def test_today_yesterday_and_seven_full_days():
    page = dashboard.page(
        plays(
            {
                day(0): {"loads": 9, "real": 3},
                day(1): {"loads": 8, "real": 5, "reached": {"first-win": 2}},
                day(7): {"loads": 1, "real": 1},
                day(8): {"loads": 4, "real": 4},
                day(40): {"loads": 900, "real": 900},
            }
        ),
        None,
        NOW,
    )
    assert '<p>Today so far<b>3</b><span class="soft">9 page loads</span></p>' in page
    assert '<p>Yesterday<b>5</b><span class="soft">8 page loads</span></p>' in page
    # The seven full days leave today out, and are set against the seven before.
    assert '<p>Last 7 full days<b>6</b><span class="soft">+2 on the 7 before</span></p>' in page
    assert "<h2>24 Dec to 30 Dec</h2>" in page
    assert "Rock &lt;Paper&gt;" in page and "<Paper>" not in page
    assert "scores service gave no answer" in page
    assert page.count('<rect class="bar"') == dashboard.DAYS
    assert "<title>30 Dec: 5</title>" in page and "900" not in page
    assert "<script" not in page and "http" not in page


def test_an_arcade_nobody_has_played_still_has_a_page():
    page = dashboard.page({"games": {}}, {"games": {}}, NOW)
    assert "<p>None yet.</p>" in page and "<svg" not in page


@pytest.mark.parametrize("most, top", [(1, 1), (3, 5), (5, 5), (6, 10), (21, 50), (101, 200)])
def test_the_scale_ends_on_a_round_number(most, top):
    assert dashboard._ceiling(most) == top


ACTIVITY = {"format": 1, "games": {"tidewater": {}}}


def test_only_the_internal_host_answers(arcade):  # noqa: F811
    upload(arcade)
    today = datetime.datetime.now(datetime.timezone.utc).date()
    arcade.store.addPlay("tidewater", today=today)
    arcade.store.addRealPlay("tidewater", today=today)
    response, body = request(arcade, "POST", "arcade:8080", "/numbers", json.dumps(ACTIVITY).encode())
    assert response.status == 200 and response.getheader("Cache-Control") == "no-store"
    assert b"Today so far<b>1</b>" in body and b"gave no answer" not in body
    assert request(arcade, "GET", "arcade", "/numbers")[0].status == 404
    for host in (API, TIDEWATER, "tidewater.example.org"):
        for method in ("GET", "POST"):
            response, body = request(arcade, method, host, "/numbers", b"" if method == "POST" else None)
            assert response.status in (404, 405) and b"Today so far" not in body


@pytest.mark.parametrize(
    "body",
    [b"", b"x", b"[]", b'{"games": 3}', b'{"games": {"a": {"2026-12-30": {"likes": "x"}}}}', b"[" * 9000],
)
def test_a_half_that_cannot_be_read_is_said_to_be_missing(arcade, body):  # noqa: F811
    response, page = request(arcade, "POST", "arcade", "/numbers", body)
    assert response.status == 200 and b"gave no answer" in page
