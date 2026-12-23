# @author Daniel McCoy Stephenson
"""The owner's page of current numbers: today so far, four weeks of days, and
the last seven full days in the weekly report's tables.

Pure: the play export and arcade-social's activity in, HTML out. arcade draws
it on its internal address only; arcade-social shows it to an operator.
"""

import datetime

from arcade import weekly

DAYS = 28

# One series, one colour; the bars carry their values as titles and the same
# numbers are in the table below them.
_STYLE = """
:root{--bar:#2a78d6}@media(prefers-color-scheme:dark){:root{--bar:#3987e5}}
.tiles{display:flex;flex-wrap:wrap;gap:1rem 2.5rem;margin:1.2rem 0}.tiles p{margin:0}
.tiles b{display:block;font-size:2rem;line-height:1.2}
svg{display:block;width:100%;height:auto;max-width:56rem}rect.bar{fill:var(--bar)}rect.day{fill:transparent}
g:hover rect.bar{opacity:.75}svg text{fill:var(--soft);font-size:12px}svg line{stroke:var(--line)}
@media(max-width:600px){svg text{font-size:24px}}
summary{cursor:pointer;padding:.6rem 0}
"""


def _perDay(plays, name, today):
    """[(date, total over every game)] for the last DAYS days, oldest first."""
    days = [today - datetime.timedelta(days=n) for n in reversed(range(DAYS))]
    games = plays["games"].values()
    return [(day, sum(g["days"].get(day.isoformat(), {}).get(name, 0) for g in games)) for day in days]


def _short(day):
    return "%d %s" % (day.day, day.strftime("%b"))


def _ceiling(most):
    """The least of 1, 2, 5, 10, 20, 50 ... that holds the highest bar."""
    step = 1
    while True:
        for lead in (1, 2, 5):
            if lead * step >= most:
                return lead * step
        step *= 10


def _chart(days):
    width, height, left, foot, top = 840, 220, 48, 28, 18
    most = _ceiling(max(n for _, n in days))
    slot = (width - left) / float(len(days))
    base, tall = height - foot, height - foot - top
    marks = []
    for value in sorted({0, most // 2, most}):
        y = base - tall * value / float(most)
        marks.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (left, width, y, y))
        marks.append('<text x="%d" y="%.1f" text-anchor="end">%d</text>' % (left - 8, y + 4, value))
    for i, (day, n) in enumerate(days):
        x, bar = left + i * slot, tall * n / float(most)
        marks.append(
            '<g><title>%s: %d</title><rect class="day" x="%.1f" y="%d" width="%.1f" height="%d"/>'
            '<rect class="bar" x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="%d"/></g>'
            % (_short(day), n, x, top, slot, tall, x + 2, base - bar, slot - 4, bar, 3 if bar > 6 else 0)
        )
        if (len(days) - 1 - i) % 7 == 0:
            last = i == len(days) - 1
            marks.append(
                '<text x="%.1f" y="%d" text-anchor="%s">%s</text>'
                % (width if last else x + slot / 2, height - 6, "end" if last else "middle", _short(day))
            )
    return '<svg viewBox="0 0 %d %d" role="img" aria-label="Real plays per day">%s</svg>' % (
        width,
        height,
        "".join(marks),
    )


def page(plays, social, now):
    """`now` is an aware UTC datetime; `social` may be None."""
    today = now.date()
    real, loads = _perDay(plays, "real", today), _perDay(plays, "loads", today)
    week = weekly.compile(plays, social, today - datetime.timedelta(days=7))
    tiles = [
        ("Today so far", real[-1][1], "%d page loads" % loads[-1][1]),
        ("Yesterday", real[-2][1], "%d page loads" % loads[-2][1]),
        (
            "Last 7 full days",
            week.total("real"),
            "%+d on the 7 before" % (week.total("real") - week.total("real", before=True)),
        ),
    ]
    rows = [(_short(day), n, loaded) for (day, n), (_, loaded) in reversed(list(zip(real, loads)))]
    body = [
        "<h1>The arcade, now</h1>",
        '<p class="soft">Real plays: someone pressed something in the game. Drawn %s UTC; days are UTC days.</p>'
        % now.strftime("%d %B %Y, %H:%M"),
        '<div class="tiles">%s</div>'
        % "".join('<p>%s<b>%d</b><span class="soft">%s</span></p>' % tile for tile in tiles),
        "<h2>Real plays per day</h2>",
        _chart(real) if any(n for _, n in real) else "<p>None yet.</p>",
        "<details><summary>These days as a table</summary>%s</details>"
        % weekly.table(("Day", "Really played", "Page loads"), rows),
        "<h2>%s to %s</h2>" % (_short(week.monday), _short(week.sunday)),
        weekly.sections(week).replace("<h2>Every game</h2>", ""),
    ]
    return weekly.document("The arcade, now", _STYLE, "\n".join(body))
