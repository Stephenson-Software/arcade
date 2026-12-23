"""The weekly report (arcade.weekly) and the commands around it."""

import datetime
import json

import pytest

from arcade import weekly
from arcade.__main__ import main
from arcade.store import Store, utcToday
from helpers import game, registryText

MONDAY = datetime.date(2026, 12, 28)
DAY = {n: (MONDAY + datetime.timedelta(days=n)).isoformat() for n in range(-14, 8)}


def plays(**games):
    return {"format": 1, "games": games}


def rps(days, milestones=("first-win", "streak-5")):
    return {"title": "Rock <Paper> Scissors", "milestones": list(milestones), "days": days}


FULL = plays(
    rps=rps(
        {
            DAY[-8]: {"loads": 99, "real": 99},  # two weeks back: in neither week
            DAY[-7]: {"loads": 5, "real": 2},
            DAY[-1]: {"loads": 5, "real": 2},
            DAY[0]: {
                "loads": 10,
                "real": 6,
                "from": {"hall": 4, "direct": 2},
                "visit": {"new": 6},
                "minutes": {"1": 5, "5": 2},
                "reached": {"first-win": 4},
            },
            DAY[6]: {
                "loads": 10,
                "real": 4,
                "from": {"hall": 3},
                "visit": {"week": 3},
                "minutes": {"1": 1, "5": 1, "15": 1},
                "reached": {"first-win": 1, "streak-5": 1},
            },
            DAY[7]: {"loads": 99, "real": 99},  # the next Monday
        }
    ),
    cave={"title": "Cave", "milestones": [], "days": {DAY[-3]: {"loads": 3}}},
    dice={"title": "Dice", "milestones": [], "days": {}},
)
SOCIAL = {"format": 1, "games": {"rps": {DAY[1]: {"scores": 3, "likes": 1}, DAY[-2]: {"scores": 1}}}}


def test_the_last_week_is_the_last_complete_one():
    for day in (MONDAY, MONDAY + datetime.timedelta(days=6)):
        assert weekly.lastWeek(day) == MONDAY - datetime.timedelta(days=7)


def test_a_week_is_added_up_beside_the_one_before():
    report = weekly.compile(FULL, SOCIAL, MONDAY)
    assert [row.slug for row in report.rows] == ["rps", "cave"]  # dice: nothing in either week
    row = report.rows[0]
    assert (row.count("real"), row.change("real")) == (10, 6)
    assert (row.count("loads"), row.change("loads")) == (20, 10)
    assert (row.count("scores"), row.change("scores"), row.count("likes")) == (3, 2, 1)
    assert row.part("from", "hall") == 7 and row.part("reached", "first-win") == 5
    assert report.rows[1].change("loads") == -3


def test_the_bands_add_up_to_the_real_plays():
    row = weekly.compile(FULL, None, MONDAY).rows[0]
    assert row.lengths() == [("under 1 min", 4), ("1 to 5 min", 3), ("5 to 15 min", 2), ("over 15 min", 1)]
    assert sum(n for _, n in row.lengths()) == row.count("real")


def test_the_report_says_what_it_cannot_say():
    notes = weekly.compile(FULL, None, MONDAY).notes
    assert any(note.startswith("Scores, achievements and likes are missing") for note in notes)
    young = plays(rps=rps({DAY[2]: {"loads": 1, "real": 1}}))
    notes = weekly.compile(young, SOCIAL, MONDAY).notes
    assert any("Real plays are counted from %s" % DAY[2] in note for note in notes)
    assert any("measured from the first report on" in note for note in notes)
    assert any("Everyone looked new" in note for note in weekly.compile(FULL, SOCIAL, MONDAY).notes)


def test_an_empty_arcade_still_makes_a_report():
    report = weekly.compile(plays(), None, MONDAY)
    assert "real plays not measured, 0 page loads (same).\n" in weekly.text(report)
    assert "<h1>Arcade, 28 December to 03 January 2027</h1>" in weekly.page(report)


def test_a_week_before_counting_began_is_not_a_week_nobody_played():
    old = {
        "title": "Old",
        "milestones": ["won"],
        "days": {DAY[1]: {"loads": 40}, DAY[7]: {"loads": 9, "real": 3}},
    }
    report = weekly.compile(plays(old=old), SOCIAL, MONDAY)
    assert not report.realMeasured and "0 real" not in weekly.text(report)
    assert "real plays not measured, 40 page loads (+40), 3 scores" in weekly.text(report)
    cells = "<td>Old</td><td>-</td><td>-</td><td>40</td><td>+40</td><td>-</td><td>0</td>"
    assert cells in weekly.page(report)
    # The first week with a count shows it, but not a change from an uncounted week.
    report = weekly.compile(plays(old=old), None, MONDAY + datetime.timedelta(days=7))
    assert "3 real plays, 9 page loads (-31)." in weekly.text(report)
    assert "<td>3</td><td>-</td><td>9</td><td>-31</td>" in weekly.page(report)
    assert "How long they played" not in weekly.page(report)


def test_a_counted_quiet_week_is_still_a_zero():
    quiet = rps({DAY[-14]: {"loads": 1, "real": 1}, DAY[0]: {"loads": 1}})
    assert "0 real plays (same)" in weekly.text(weekly.compile(plays(rps=quiet), SOCIAL, MONDAY))


def test_the_page_is_whole_and_escaped():
    page = weekly.page(weekly.compile(FULL, SOCIAL, MONDAY))
    assert "Rock &lt;Paper&gt; Scissors" in page and "<Paper>" not in page
    assert "<td>first win</td><td>5</td><td>50%</td>" in page
    assert "<td>hall</td><td>7</td><td>70%</td>" in page
    assert "<td>not said</td><td>1</td><td>10%</td>" in page
    assert "http" not in page  # nothing fetched when it is opened


def test_from_the_store_to_the_page(tmp_path, capsys):
    registry = tmp_path / "games.yaml"
    registry.write_text(registryText([game("rps", kind="static"), game("tidewater")]))
    listed = tmp_path / "milestones.json"
    listed.write_text('{"rps": ["first-win"]}')
    where = ["--registry", str(registry), "--milestones", str(listed)]
    assert main(["check-milestones"] + where) == 0
    store = Store(str(tmp_path / "data"))
    today = utcToday()
    store.addPlay("rps", today=today)
    store.addRealPlay("rps", today=today)
    store.addPlay("rps", today=today - datetime.timedelta(days=500))
    capsys.readouterr()
    assert main(["export-plays", "--data", str(tmp_path / "data")] + where) == 0
    export = json.loads(capsys.readouterr().out)
    assert export["games"]["rps"]["days"] == {today.isoformat(): {"loads": 1, "real": 1}}
    first = (today - datetime.timedelta(days=399)).isoformat()
    assert (export["from_day"], export["to_day"], export["made_at"][:10]) == (
        first,
        today.isoformat(),
        today.isoformat(),
    )
    assert export["games"]["rps"]["milestones"] == ["first-win"] and "tidewater" in export["games"]
    (tmp_path / "plays.json").write_text(json.dumps(export))
    out = tmp_path / "reports"
    args = ["weekly-report", "--plays", str(tmp_path / "plays.json"), "--out", str(out)]
    assert main(args + ["--week", today.isoformat()]) == 0
    assert "1 real plays, 1 page loads (+1)." in capsys.readouterr().out
    assert [p.name for p in out.iterdir()] == ["%s.html" % weekly.weekOf(today)]
    (tmp_path / "plays.json").write_text('{"format": 2}')
    assert main(args) == 1


def test_a_milestone_of_an_unknown_game_is_refused(tmp_path, capsys):
    (tmp_path / "games.yaml").write_text("games: []\n")
    (tmp_path / "milestones.json").write_text('{"rps": ["won"]}')
    where = ["--registry", str(tmp_path / "games.yaml"), "--milestones", str(tmp_path / "milestones.json")]
    assert main(["check-milestones"] + where) == 1
    (tmp_path / "milestones.json").write_text("{")
    assert main(["check-milestones"] + where) == 1
    assert main(["export-plays", "--data", str(tmp_path / "nowhere")] + where) == 1
