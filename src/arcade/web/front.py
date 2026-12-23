# @author Daniel McCoy Stephenson
"""play.<base>'s own pages: the list of games and the small files beside it.

Answered on that host only: on a game's host these paths are the game's."""

import json

from arcade import __version__, activity, filters, hosting, landing


class FrontPages(object):
    """The landing page, /random, /version.json, /robots.txt and /og.png."""

    def __init__(self, arcade):
        self.arcade = arcade

    def landing(self, x, theme=None):
        if self.arcade.config.landingMode == "redirect" and theme is None:
            x.send(302, b"", headers=(("Location", self.arcade.config.landingUrl),))
            return
        body = landing.render(
            self.arcade.hosting.games(),
            self.arcade.config.domain,
            self.arcade.config.landingUrl,
            deployed=lambda slug: self.arcade.store.current(slug) is not None,
            plays=self.arcade.store.plays,
            added=lambda game: hosting.addedOf(game, self.arcade.store),
            query=x.query(),
            theme=theme,
            weekly=lambda slug: self.arcade.store.recentPlays(slug, activity.WINDOW_DAYS),
            notes=self.arcade.hosting.notesFor,
        )
        x.send(
            200,
            body,
            "text/html; charset=utf-8",
            headers=(
                ("Content-Security-Policy", landing.CSP),
                ("X-Content-Type-Options", "nosniff"),
                ("Referrer-Policy", "strict-origin-when-cross-origin"),
                # Generated from the registry, which can change at any time.
                ("Cache-Control", "public, max-age=60"),
            ),
        )

    def random(self, x):
        """A 302 to one deployed game, picked at random among those the
        query's chips allow (/random?tag=halloween): the landing page's
        "Random game" without script. Back to the list if none is live."""
        chosen = filters.Filter.parse(x.query())
        pool = []
        for game in self.arcade.hosting.games():
            if self.arcade.store.current(game.slug) is None:
                continue
            if chosen.active and not chosen.matches(self.arcade.hosting.describe(game)):
                continue
            pool.append(game)
        if pool:
            location = "https://%s.%s/" % (self.arcade.chooser.choose(pool).slug, self.arcade.config.domain)
        else:
            location = "/" + ("?" + chosen.query() if chosen.query() else "")
        x.send(302, b"", headers=(("Location", location), ("Cache-Control", "no-store")))

    def version(self, x):
        # The version of the code this process is running, so a deploy can
        # be verified by the version it reports. Only on the API host: on a
        # game's host /version.json belongs to the game (a static site may
        # ship its own), so it is never answered there.
        body = json.dumps({"version": __version__}).encode("utf-8")
        x.send(200, body, "application/json", headers=(("Cache-Control", "no-store"),))

    def robots(self, x):
        x.send(200, landing.ROBOTS.encode("utf-8"), headers=(("Cache-Control", "public, max-age=3600"),))

    def ogImage(self, x):
        """The landing page's share card."""
        x.send(200, landing.ogImage(), "image/png", headers=(("Cache-Control", "public, max-age=86400"),))
