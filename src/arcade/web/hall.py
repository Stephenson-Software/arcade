# @author Daniel McCoy Stephenson
"""play.<base>/hall/: the walkable hall (arcade.hall)."""

import hashlib
import json
import re
from urllib.parse import parse_qs

from arcade import filters, hall, precompress

_FETCHED = re.compile(r"^fetched/([a-z0-9][a-z0-9-]{0,62})\.jpg$")


class HallPages(object):
    """What /hall and the names under it answer."""

    def __init__(self, arcade):
        self.arcade = arcade

    def get(self, x, path):
        query = x.query()
        if path == "/hall":
            # Relative URLs in the page resolve under /hall/.
            x.send(301, b"", headers=(("Location", "/hall/" + ("?" + query if query else "")),))
            return
        name = path[len("/hall/") :]
        if name in ("", "index.html"):
            self._page(x)
            return
        if name == "layout.json":
            self._layout(x)
            return
        fetched = _FETCHED.match(name)
        if fetched:
            # A trailer still arcade fetched itself (arcade.remote), for a
            # cabinet with no poster in hall_assets/posters/.
            stored = self.arcade.posters.file(fetched.group(1))
            if stored is None:
                x.text(404, "Not found")
                return
            x.stream(stored, "image/jpeg", '"%s"' % hall.etag(stored), backfill=False)
            return
        stored = hall.asset_path(name)
        if stored is None:
            x.text(404, "Not found")
            return
        x.stream(stored, precompress.guessType(name), '"%s"' % hall.etag(stored), backfill=False, ranges=True)

    def _page(self, x):
        # Cross-origin isolated only when asked (?isolated=1): an
        # isolated hall can frame a tak or Roam build, which needs
        # SharedArrayBuffer; a plain one can frame every other game.
        params = parse_qs(x.query())
        x.isolate = params.get("isolated", [""])[0] == "1"
        # A link to one cabinet (?at=<slug>) unfurls with that game's
        # title and card; anything else with the hall's.
        game = self.arcade.hosting.games().get(params.get("at", [""])[0])
        body = (
            hall.page(self.arcade.config.domain, game.slug, game.title)
            if game
            else hall.page(self.arcade.config.domain)
        )
        tag = '"hall-page-%s-%s"' % (
            hashlib.sha256(body).hexdigest()[:16],
            "iso" if x.isolate else "plain",
        )
        headers = (
            ("ETag", tag),
            ("Cache-Control", "no-cache"),
            ("Content-Security-Policy", hall.csp(self.arcade.config.domain)),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "strict-origin-when-cross-origin"),
        )
        if x.headers.get("If-None-Match") == tag:
            x.notModified(headers)
            return
        x.send(200, body, "text/html; charset=utf-8", headers=headers)

    def _layout(self, x):
        registry = self.arcade.hosting.games()
        games = [self.arcade.hosting.describe(game) for game in registry]
        # ?season=halloween (or none) shows a season's decor on any date, for testing.
        season = parse_qs(x.query()).get("season", [None])[0]
        # ?tag=halloween (and org, engine): the cabinets that match stay lit, the rest go dark.
        doc = hall.served_layout(
            games,
            self.arcade.config.hallEmbed,
            season=season,
            chosen=filters.Filter.parse(x.query()),
            fetched=self.arcade.posters.url,
        )
        if season is None:
            # A walk left in this hall is clamped against this room (a
            # filter moves nothing; ?season= is for testing only).
            self.arcade.layouts.remember(doc)
        body = (json.dumps(doc, indent=1) + "\n").encode("utf-8")
        x.send(200, body, "application/json", headers=(("Cache-Control", "no-cache"),))
