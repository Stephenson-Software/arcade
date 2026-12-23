# @author Daniel McCoy Stephenson
"""What a game page's report may say about one play, and nothing more.

The page hook (src/arcade/page/real-play.js) sends a short form-encoded body:

    from=hall&visit=new                the first input
    from=hall&visit=new&minutes=5      five minutes of play reached
    from=hall&visit=new&reached=won    a milestone the game announced

Every value is one of a closed list, so a report can carry no identifier and
no free text: anything else is dropped here and never stored. A page that
asked not to be tracked, or an older script, sends no body; its real play is
counted all the same.

Pure: text in, value out.
"""

from urllib.parse import parse_qsl

# Where the page was opened from: arcade's list of games, the hall, the rest of
# the owner's site, any other site, or nothing the browser would say.
SOURCES = ("list", "hall", "site", "elsewhere", "direct")
# When this browser last played this game: never, within 7 days, before that.
VISITS = ("new", "week", "older")
# The minutes of play a page reports reaching.
MINUTES = (1, 5, 15)


class Details(object):
    """One report, checked. None for anything the page did not say."""

    __slots__ = ("source", "visit", "minutes", "reached")

    def __init__(self, source=None, visit=None, minutes=None, reached=None):
        self.source = source
        self.visit = visit
        self.minutes = minutes
        self.reached = reached

    def onArrival(self):
        """The (kind, name) marks counted once, with the real play itself."""
        return [(kind, name) for kind, name in (("from", self.source), ("visit", self.visit)) if name]

    def later(self):
        """The marks counted once each as the play goes on. A length implies
        the shorter ones, so the counts can only fall as the minutes rise."""
        marks = [("minutes", str(m)) for m in MINUTES if self.minutes and m <= self.minutes]
        return marks + ([("reached", self.reached)] if self.reached else [])


def parse(text, milestones):
    """The Details in a report's body; `milestones` are the game's own ids."""
    try:
        said = dict(parse_qsl(text, max_num_fields=8))
    except ValueError:
        return Details()

    def oneOf(name, allowed):
        value = said.get(name)
        return value if value in allowed else None

    minutes = oneOf("minutes", [str(m) for m in MINUTES])
    return Details(
        source=oneOf("from", SOURCES),
        visit=oneOf("visit", VISITS),
        minutes=int(minutes) if minutes else None,
        reached=oneOf("reached", milestones),
    )
