# @author Daniel McCoy Stephenson
"""The API's public reads: the games, how busy they are, and their files."""

import json
import shutil
import tempfile

from arcade import activity, bundle, filters


class GameReads(object):
    """GET /api/games, /api/games/<slug>, /api/activity and the bundles."""

    def __init__(self, arcade):
        self.arcade = arcade

    def games(self, x):
        # ?tag=, ?org=, ?engine=, ?q= narrow the list and ?sort= orders it, as on the landing page.
        chosen = filters.Filter.parse(x.query())
        described = [self.arcade.hosting.describe(game) for game in self.arcade.hosting.games()]
        if chosen.active:
            described = [game for game in described if chosen.matches(game)]
        if chosen.sort != "name":
            described = chosen.order(described)
        x.json(200, {"games": described}, public=True)

    def game(self, x, slug):
        game = self.arcade.hosting.games().get(slug)
        if game is None:
            x.json(404, {"error": "no such game"})
            return
        x.json(200, self.arcade.hosting.describe(game), public=True)

    def activity(self, x):
        # The hall's ghosts: a 0..4 level per game, never a count (RFC 0030 §2.2).
        doc = activity.document(
            [game.slug for game in self.arcade.hosting.games()],
            lambda slug: self.arcade.store.recentPlays(slug, activity.WINDOW_DAYS),
        )
        body = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
        maxAge = activity.maxAge(self.arcade.clock.utcNow())
        headers = (
            ("Access-Control-Allow-Origin", "*"),
            ("Cache-Control", "public, max-age=%d" % maxAge),
        )
        x.send(200, body, "application/json", headers=headers)

    def bundle(self, x, slug):
        """The live version's files as one uncompressed tar, so a game can be kept
        and played offline: what was uploaded, less arcade's own bookkeeping and
        the gzip siblings it wrote. Public, like the game itself; not a play."""
        game = self.arcade.hosting.games().get(slug)
        version = self.arcade.store.current(slug) if game else None
        if version is None:
            x.json(404, {"error": "no such game" if game is None else "not deployed yet"})
            return
        with tempfile.TemporaryFile() as spool:
            bundle.writeTar(self.arcade.store.versionDirectory(slug, version), spool)
            size = spool.tell()
            spool.seek(0)
            x.send_response(200)
            x.send_header("Content-Type", "application/x-tar")
            x.send_header("Content-Length", str(size))
            x.send_header("Content-Disposition", 'attachment; filename="%s-%s.tar"' % (slug, version))
            x.send_header("X-Arcade-Version", version)
            x.send_header("Access-Control-Allow-Origin", "*")
            x.send_header("Cache-Control", "no-cache")
            x.end_headers()
            if x.command != "HEAD":
                shutil.copyfileobj(spool, x.wfile)
