"""The daily totals kept for good (arcade.history, through arcade.store.Store)."""

import datetime
import json
import os

import pytest

from arcade.milestones import MilestonesError, parse
from arcade.store import Store

START = datetime.date(2026, 11, 20)


def days(n):
    return START + datetime.timedelta(days=n)


def test_history_outlives_the_working_counts_and_the_year(tmp_path):
    store = Store(str(tmp_path))
    for n in range(60):
        store.addPlay("rps", today=days(n))
        store.addRealPlay("rps", today=days(n))
    assert len(store.daily("rps")) == len(store.realDaily("rps")) == 35
    kept = store.history("rps")
    assert sorted(kept) == [days(n).isoformat() for n in range(60)]
    assert set(map(json.dumps, kept.values())) == {'{"loads": 1, "real": 1}'}
    names = sorted(n for n in os.listdir(str(tmp_path / "rps")) if "history" in n)
    assert names == [".play-history-2026.json", ".play-history-2027.json"]  # and no temporaries


def test_days_from_before_the_history_are_brought_in(tmp_path):
    store = Store(str(tmp_path))
    os.makedirs(str(tmp_path / "rps"))
    old = {days(0).isoformat(): 7, days(1).isoformat(): 2}
    (tmp_path / "rps" / ".plays-daily").write_text(json.dumps(old))
    # Read before anything was written, and kept though the next play is after
    # the working counts have let them go.
    assert store.history("rps") == {day: {"loads": n} for day, n in old.items()}
    store.addPlay("rps", today=days(90))
    assert list(store.daily("rps")) == [days(90).isoformat()]
    assert store.history("rps")[days(0).isoformat()] == {"loads": 7}


def test_a_crash_between_the_two_files_heals(tmp_path, monkeypatch):
    from arcade import history

    store = Store(str(tmp_path))
    with monkeypatch.context() as broken:
        broken.setattr(history, "remember", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        with pytest.raises(OSError):
            store.addPlay("rps", today=days(0))
    store.addPlay("rps", today=days(1))
    assert history.read(str(tmp_path / "rps")) == {
        days(0).isoformat(): {"loads": 1},
        days(1).isoformat(): {"loads": 1},
    }


def test_a_damaged_history_is_set_aside_not_overwritten(tmp_path):
    store = Store(str(tmp_path))
    store.addPlay("rps", today=days(0))
    path = tmp_path / "rps" / ".play-history-2026.json"
    path.write_text('{"2026-01-01": {"loa')
    store.addPlay("rps", today=days(1))
    assert (tmp_path / "rps" / ".play-history-2026.json.unreadable").read_text() == '{"2026-01-01": {"loa'
    assert store.history("rps") == {days(0).isoformat(): {"loads": 1}, days(1).isoformat(): {"loads": 1}}


def test_what_is_not_a_count_is_left_out(tmp_path):
    store = Store(str(tmp_path))
    os.makedirs(str(tmp_path / "rps"))
    raw = {
        "2026-01-01": {"loads": -1, "real": True, "from": {"hall": 2, "x": "y"}, "who": "dan"},
        "x": {},
        "2026-01-02": 3,
    }
    (tmp_path / "rps" / ".play-history-2026.json").write_text(json.dumps(raw))
    assert store.history("rps") == {"2026-01-01": {"from": {"hall": 2}}}


@pytest.mark.parametrize(
    "text, message",
    [
        ("[]", "an object"),
        ("{", "not JSON"),
        ('{"Rps": []}', "bad slug"),
        ('{"rps": "won"}', "every id"),
        ('{"rps": ["Won"]}', "every id"),
        ('{"rps": ["won", "won"]}', "listed twice"),
        ('{"rps": [], "rps": []}', "a game is listed twice"),
        (json.dumps({"rps": ["m%d" % n for n in range(21)]}), "at most 20"),
    ],
)
def test_a_bad_milestones_file_says_why(text, message):
    with pytest.raises(MilestonesError, match=message):
        parse(text)
