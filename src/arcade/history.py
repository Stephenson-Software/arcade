# @author Daniel McCoy Stephenson
"""Each game's daily totals, kept for good.

    <root>/<slug>/.play-history-<year>.json
    {"2026-12-22": {"loads": 9, "real": 4, "from": {"hall": 3, "direct": 1},
                    "visit": {"new": 4}, "minutes": {"1": 3, "5": 1},
                    "reached": {"level-2": 2}}}

The server's own working counts (store.py's .plays-daily and
.real-plays-daily) keep 35 days, because pages read them; this is the record
behind them, read only by a person's report. It is totals per UTC day and
nothing else: no visitor, no time of day, and no link between one total and
another. Each breakdown is counted on its own, so it cannot be said that the
visitor from the hall is the one who reached level 2.

One file per year keeps each write small. Callers hold the store's lock.
"""

import datetime
import json
import os

COUNTS = ("loads", "real")
BREAKDOWNS = ("from", "visit", "minutes", "reached")
_PREFIX = ".play-history-"


def _count(n):
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


def _clean(raw):
    """What of a parsed file is a day of counts; the rest is left out."""
    days = {}
    for day, totals in raw.items() if isinstance(raw, dict) else ():
        try:
            datetime.date.fromisoformat(day)
        except (TypeError, ValueError):
            continue
        if not isinstance(totals, dict):
            continue
        kept = {name: totals[name] for name in COUNTS if _count(totals.get(name))}
        for name in BREAKDOWNS:
            parts = totals.get(name)
            parts = {k: n for k, n in parts.items() if _count(n)} if isinstance(parts, dict) else {}
            if parts:
                kept[name] = parts
        days[day] = kept
    return days


def _path(directory, year):
    return os.path.join(directory, "%s%s.json" % (_PREFIX, year))


def _readYear(directory, year):
    try:
        with open(_path(directory, year), "r", encoding="utf-8") as source:
            return _clean(json.load(source))
    except (OSError, ValueError):
        return {}


def read(directory):
    """Every recorded day of one game, {"YYYY-MM-DD": totals}."""
    try:
        names = os.listdir(directory)
    except OSError:
        return {}
    days = {}
    for name in sorted(names):
        if name.startswith(_PREFIX) and name.endswith(".json"):
            days.update(_readYear(directory, name[len(_PREFIX) : -len(".json")]))
    return days


def _update(directory, write, change, wanted):
    """Apply change(days) to each year in `wanted` and write the ones it moved.
    A year file that is there but unreadable is set aside, never overwritten."""
    for year in sorted(wanted):
        path = _path(directory, year)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as source:
                    json.load(source)
            except ValueError:
                os.replace(path, path + ".unreadable")
        days = _readYear(directory, year)
        before = json.dumps(days, sort_keys=True)
        change(year, days)
        after = json.dumps(days, sort_keys=True)
        if after != before:
            write(directory, os.path.basename(path), ".history-", after + "\n")


def remember(directory, measure, counts, write):
    """Copy a measure's working counts ({day: n}) into the record. Copying all
    of them, not only today's, brings in the days from before this record was
    kept, and repairs one a crash left behind. A total never goes down."""

    def copy(year, days):
        for day, n in counts.items():
            if day.startswith(year + "-"):
                totals = days.setdefault(day, {})
                totals[measure] = max(n, totals.get(measure, 0))

    _update(directory, write, copy, {day[:4] for day in counts})


def mark(directory, day, marks, write):
    """One more of each (breakdown, name) on `day`."""

    def add(year, days):
        totals = days.setdefault(day, {})
        for kind, name in marks:
            parts = totals.setdefault(kind, {})
            parts[name] = parts.get(name, 0) + 1

    _update(directory, write, add, {day[:4]})
