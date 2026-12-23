# @author Daniel McCoy Stephenson
"""Every game's daily totals as one document: what `export-plays` prints and
the numbers page draws. Pure: the history and the milestones are passed in."""

import datetime

DAYS = 400


def document(games, historyOf, milestonesOf, now, days=DAYS):
    """`days` whole UTC days up to and including `now`'s, which is unfinished.
    A reader may replace exactly the days from `from_day` to `to_day`."""
    first = (now.date() - datetime.timedelta(days=days - 1)).isoformat()
    last = now.date().isoformat()
    return {
        "format": 1,
        "from_day": first,
        "to_day": last,
        "made_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "games": {
            game.slug: {
                "title": game.title,
                "milestones": list(milestonesOf(game.slug)),
                "days": {day: totals for day, totals in historyOf(game.slug).items() if first <= day <= last},
            }
            for game in games
        },
    }
