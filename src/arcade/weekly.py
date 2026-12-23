# @author Daniel McCoy Stephenson
"""The weekly report: each game's week beside the week before.

Pure: two exports in (`python -m arcade export-plays`, and arcade-social's
`python -m arcade_social export-activity`), one Report out, drawn as an HTML
page or a few lines of text. It runs on the owner's machine, not the server.

Everything is a count of visitors per game per UTC day, added up over the
week: someone who played on three days counts three times.
"""

import datetime
import html

from arcade.hosting.details import MINUTES

SOURCE_NAMES = (
    ("list", "arcade list"),
    ("hall", "hall"),
    ("site", "main site and its games page"),
    ("elsewhere", "other sites"),
    ("direct", "direct or unknown"),
)
VISIT_NAMES = (("new", "first time here"), ("week", "back within a week"), ("older", "back after longer"))
# Below this many real plays a share says more about one visitor than the game.
FEW = 10


def weekOf(day):
    """The Monday of the week `day` is in."""
    return day - datetime.timedelta(days=day.weekday())


def lastWeek(today):
    """The Monday of the last complete week before `today`."""
    return weekOf(today) - datetime.timedelta(days=7)


def _added(days, monday):
    """One total for the seven days from `monday`: counts added, breakdowns
    added part by part."""
    total = {}
    for n in range(7):
        for name, value in days.get((monday + datetime.timedelta(days=n)).isoformat(), {}).items():
            if isinstance(value, dict):
                parts = total.setdefault(name, {})
                for part, count in value.items():
                    parts[part] = parts.get(part, 0) + count
            else:
                total[name] = total.get(name, 0) + value
    return total


class Row(object):
    """One game's week (`now`) and the one before (`before`), as totals."""

    def __init__(self, slug, title, milestones, now, before):
        self.slug = slug
        self.title = title
        self.milestones = milestones
        self.now = now
        self.before = before

    def count(self, name, before=False):
        return (self.before if before else self.now).get(name, 0)

    def change(self, name):
        return self.count(name) - self.count(name, before=True)

    def part(self, kind, name):
        return self.now.get(kind, {}).get(name, 0)

    def lengths(self):
        """[(label, plays)] in bands. The pages report minutes reached, so
        each band is the plays that got that far and no further."""
        reached = [self.count("real")] + [self.part("minutes", str(m)) for m in MINUTES]
        labels = ["under 1 min"] + ["%d to %d min" % pair for pair in zip(MINUTES, MINUTES[1:])]
        labels.append("over %d min" % MINUTES[-1])
        return [(label, max(0, a - b)) for label, a, b in zip(labels, reached, reached[1:] + [0])]


class Report(object):
    """`rows` are the games with anything to say, most played first."""

    def __init__(self, monday, rows, realSince, detailsSince, notes, social=True):
        self.monday = monday
        self.rows = rows
        self.realSince = realSince
        self.detailsSince = detailsSince
        self.notes = notes
        self.social = social  # whether scores, achievements and likes were at hand

    @property
    def sunday(self):
        return self.monday + datetime.timedelta(days=6)

    def _measured(self, since):
        return since is not None and since <= self.sunday.isoformat()

    @property
    def realMeasured(self):
        """Whether real plays were counted on any day of the week: a zero
        from before that would read as nobody having played."""
        return self._measured(self.realSince)

    @property
    def detailsMeasured(self):
        return self._measured(self.detailsSince)

    @property
    def realComparable(self):
        """Whether the whole week before was counted too."""
        before = self.monday - datetime.timedelta(days=7)
        return self.realSince is not None and self.realSince <= before.isoformat()

    def total(self, name, before=False):
        return sum(row.count(name, before) for row in self.rows)

    def together(self):
        """Every game's week as one Row."""
        total = {}
        for row in self.rows:
            for kind, value in row.now.items():
                if isinstance(value, dict):
                    parts = total.setdefault(kind, {})
                    for part, n in value.items():
                        parts[part] = parts.get(part, 0) + n
                else:
                    total[kind] = total.get(kind, 0) + value
        return Row("", "All games", (), total, {})


def _firstDay(games, has):
    found = [day for game in games.values() for day, totals in game["days"].items() if has(totals)]
    return min(found) if found else None


def compile(plays, social, monday):
    """The Report for the week from `monday`. `social` may be None: the play
    counts still make a report, which says what is missing."""
    games, activity = plays["games"], (social or {"games": {}})["games"]
    rows = []
    for slug in sorted(set(games) | set(activity)):
        game = games.get(slug, {"title": slug, "days": {}})
        both = []
        for start in (monday, monday - datetime.timedelta(days=7)):
            total = _added(game["days"], start)
            total.update(_added(activity.get(slug, {}), start))
            both.append(total)
        if any(both):
            rows.append(Row(slug, game["title"], tuple(game.get("milestones", ())), *both))
    rows.sort(key=lambda row: (-row.count("real"), -row.count("loads"), row.slug))
    realSince = _firstDay(games, lambda totals: totals.get("real"))
    detailsSince = _firstDay(games, lambda totals: totals.get("from"))
    notes = []
    previous = (monday - datetime.timedelta(days=7)).isoformat()
    if social is None:
        notes.append("Scores, achievements and likes are missing: the scores service gave no answer.")
    if realSince is None or realSince > previous:
        notes.append(
            "Real plays are counted from %s, so a comparison with a week before that means nothing."
            % (realSince or "the first one on")
        )
    if detailsSince is None or detailsSince > monday.isoformat():
        notes.append(
            "Lengths, arrivals and returning players are measured from %s; earlier plays show as under a minute."
            % (detailsSince or "the first report on")
        )
    elif detailsSince > (monday - datetime.timedelta(days=28)).isoformat():
        notes.append("Everyone looked new when returning players were first measured (%s)." % detailsSince)
    return Report(monday, rows, realSince, detailsSince, notes, social is not None)


# --- drawing ----------------------------------------------------------------


def _signed(n):
    return "%+d" % n if n else "same"


def _share(part, whole):
    return "%d%%" % round(100.0 * part / whole) if whole else "-"


def _summary(report):
    """The week in one line, saying what was not measured instead of zero."""
    real = "real plays not measured"
    if report.realMeasured:
        real = "%d real plays" % report.total("real")
        if report.realComparable:
            real += " (%s)" % _signed(report.total("real") - report.total("real", True))
    loads = _signed(report.total("loads") - report.total("loads", True))
    parts = [real, "%d page loads (%s)" % (report.total("loads"), loads)]
    if report.social:
        parts += ["%d scores" % report.total("scores"), "%d new likes" % report.total("likes")]
    return ", ".join(parts) + "."


def text(report):
    """A few lines for a log or a notification."""
    lines = ["Arcade, %s to %s: %s" % (report.monday, report.sunday, _summary(report))]
    for row in report.rows[:5]:
        real = "%4d real of %4d" % (row.count("real"), row.count("loads"))
        loads = "%4d page loads" % row.count("loads")
        lines.append("  %-26s %s" % (row.title[:26], real if report.realMeasured else loads))
    return "\n".join(lines + report.notes) + "\n"


STYLE = """
:root{color-scheme:light dark;--ink:#1c1f26;--soft:#5d6472;--line:#d9dde5;--page:#fff}
@media(prefers-color-scheme:dark){:root{--ink:#e8eaf0;--soft:#a3aab8;--line:#343a47;--page:#14171d}}
body{font:16px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--page);max-width:70rem;margin:0 auto;padding:1.5rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1.15rem;margin:2.2rem 0 .5rem}p{margin:.4rem 0;max-width:46rem}.soft{color:var(--soft)}
.wide{overflow-x:auto}table{border-collapse:collapse;width:100%}
th,td{padding:.35rem .7rem;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap;font-variant-numeric:tabular-nums}
th{font-weight:600;color:var(--soft)}th:first-child,td:first-child{text-align:left;padding-left:0}td:first-child{white-space:normal}
.few{color:var(--soft)}.groups{display:grid;grid-template-columns:repeat(auto-fit,minmax(17rem,1fr));gap:0 2.5rem}
"""


def table(head, rows):
    cells = lambda tag, values: "".join("<%s>%s</%s>" % (tag, v, tag) for v in values)  # noqa: E731
    return '<div class="wide"><table><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        cells("th", head),
        "".join("<tr>%s</tr>" % cells("td", row) for row in rows),
    )


def _parts(heading, pairs, whole):
    rows = [(html.escape(label), n, _share(n, whole)) for label, n in pairs]
    return "<section><h2>%s</h2>%s</section>" % (html.escape(heading), table(("", "Plays", "Share"), rows))


def sections(report):
    """The report's tables as HTML, under whatever heading a page gives them.
    A dash stands for what was not measured."""
    known = lambda measured, value: value if measured else "-"  # noqa: E731
    games = []
    for row in report.rows:
        real, loads = row.count("real"), row.count("loads")
        share = _share(real, loads)
        games.append(
            (
                html.escape(row.title),
                known(report.realMeasured, real),
                known(report.realComparable, _signed(row.change("real"))),
                loads,
                _signed(row.change("loads")),
                known(report.realMeasured, '<span class="few">%s</span>' % share if loads < FEW else share),
                known(report.social, row.count("scores")),
                known(report.social, row.count("unlocks")),
                known(report.social, row.count("likes")),
            )
        )
    together = report.together()
    real = together.count("real")
    said = sum(together.part("from", key) for key, _ in SOURCE_NAMES)
    sources = [(name, together.part("from", key)) for key, name in SOURCE_NAMES]
    back = [(name, together.part("visit", key)) for key, name in VISIT_NAMES]
    unsaid = [("not said", max(0, real - said))] if real > said else []
    unsaidVisit = real - sum(n for _, n in back)
    lengths = [
        [html.escape(row.title), row.count("real")] + [n for _, n in row.lengths()]
        for row in report.rows
        if row.now.get("minutes")
    ]
    steps = [
        "<section><h2>%s</h2>%s</section>"
        % (
            html.escape(row.title),
            table(
                ("Reached", "Plays", "Share"),
                [("started playing", row.count("real"), "")]
                + [
                    (
                        html.escape(m.replace("-", " ")),
                        row.part("reached", m),
                        _share(row.part("reached", m), row.count("real")),
                    )
                    for m in row.milestones
                ],
            ),
        )
        for row in report.rows
        if row.milestones and row.count("real")
    ]
    body = [
        "".join('<p class="soft">%s</p>' % html.escape(note) for note in report.notes),
        "<h2>Every game</h2>",
        table(
            (
                "Game",
                "Really played",
                "Change",
                "Page loads",
                "Change",
                "Played of loads",
                "Scores",
                "Achievements",
                "New likes",
            ),
            games,
        ),
        '<p class="soft">Changes are against the week before. Each visitor counts once per game per day, so '
        "someone who played on three days counts three times. A share in grey is of fewer than %d loads. "
        "A dash means it was not measured.</p>" % FEW,
    ]
    if real and report.detailsMeasured:
        body.append('<div class="groups">')
        body.append(_parts("How long they played", together.lengths(), real))
        body.append(_parts("Where they came from", sources + unsaid, real))
        body.append(
            _parts(
                "Had they been here before",
                back + ([("not said", unsaidVisit)] if unsaidVisit > 0 else []),
                real,
            )
        )
        body.append("</div>")
    if lengths:
        body.append("<h2>How long, by game</h2>")
        body.append(table(["Game", "Really played"] + [label for label, _ in together.lengths()], lengths))
    if steps:
        body.append(
            '<h2>How far they got</h2><p class="soft">Counted for games that announce milestones.</p>'
        )
        body.append('<div class="groups">%s</div>' % "".join(steps))
    return "\n".join(body)


def document(title, style, body):
    """One HTML page that needs nothing else: no script, nothing fetched."""
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        "<title>%s</title><style>%s</style></head><body>%s</body></html>\n"
        % (html.escape(title), STYLE + style, body)
    )


def page(report):
    """The report as one HTML page."""
    heading = "<h1>Arcade, %s to %s</h1>\n<p>%s</p>\n" % (
        report.monday.strftime("%d %B"),
        report.sunday.strftime("%d %B %Y"),
        html.escape(_summary(report)),
    )
    return document("Arcade week of %s" % report.monday, "", heading + sections(report))
