# @author Daniel McCoy Stephenson
"""The owner's numbers page, on the internal host only.

arcade has no sign-in, so it never shows this to a visitor: arcade-social asks
for it over the containers' own network, sending its half of the numbers, and
passes the page on to a signed-in operator."""

import json

from arcade import dashboard, playexport

MAX_ACTIVITY_BYTES = 4 * 1024 * 1024
# What the page can need: four weeks of days, and the week before the last.
DAYS = dashboard.DAYS


class NumbersPage(object):
    """POST /numbers, with arcade-social's `export-activity` as the body."""

    def __init__(self, arcade):
        self.arcade = arcade

    def page(self, x):
        length = x.contentLength() or 0
        if length > MAX_ACTIVITY_BYTES:
            x.close_connection = True
            x.text(413, "Too much activity")
            return
        now = self.arcade.clock.utcNow()
        plays = playexport.document(
            self.arcade.hosting.games(),
            self.arcade.store.history,
            self.arcade.hosting.milestones.of,
            now,
            DAYS,
        )
        body = dashboard.page(plays, self._activity(x.rfile.read(length)), now)
        x.send(
            200, body.encode("utf-8"), "text/html; charset=utf-8", headers=(("Cache-Control", "no-store"),)
        )

    @staticmethod
    def _activity(raw):
        """The other half, or None: the page then says it is missing."""
        try:
            said = json.loads(raw.decode("utf-8"))
            for days in said["games"].values():
                for totals in days.values():
                    if not all(type(n) is int for n in totals.values()):
                        return None
            return {"games": said["games"]}
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return None
