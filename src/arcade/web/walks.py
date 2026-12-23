# @author Daniel McCoy Stephenson
"""Walk replays left in the hall (RFC 0030 §3)."""

import json

from arcade import hall, walks


class WalkReplays(object):
    """POST /api/walks and GET /api/walks/today."""

    def __init__(self, arcade):
        self.arcade = arcade

    def leave(self, x):
        length = x.contentLength()
        if length is None:
            x.close_connection = True
            x.json(411, {"error": "Content-Length is required"})
            return
        if length > walks.MAX_BODY:
            x.close_connection = True
            x.json(413, {"error": "a walk is at most %d bytes" % walks.MAX_BODY})
            return
        data = x.rfile.read(length)
        try:
            payload = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            x.json(400, {"error": "expected a JSON walk"})
            return
        key = payload.get("layout") if isinstance(payload, dict) else None
        if isinstance(key, str) and self.arcade.layouts.get(key) is None:
            # Not served since this process started: today's hall may be it.
            self.arcade.layouts.remember(self._currentLayout())
        try:
            walk = walks.clean(payload, self.arcade.layouts)
        except walks.Refused as e:
            x.json(400, {"error": str(e)})
            return
        if not self.arcade.walkLimit.allow(x.client()):
            x.json(429, {"error": "one walk per visitor every %d minutes" % (walks.RATE_WINDOW // 60)})
            return
        try:
            self.arcade.walks.add(walk)
        except OSError as e:
            self.arcade.log("could not keep a walk: %s" % e)
            x.json(503, {"error": "the walk could not be kept"})
            return
        x.json(202, {"kept": True})

    def _currentLayout(self):
        games = [self.arcade.hosting.describe(game) for game in self.arcade.hosting.games()]
        return hall.served_layout(games, self.arcade.config.hallEmbed, fetched=self.arcade.posters.url)

    def today(self, x):
        x.json(200, {"dt": walks.DT, "walks": self.arcade.walks.sample()}, cache="public, max-age=60")
