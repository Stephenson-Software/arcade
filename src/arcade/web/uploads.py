# @author Daniel McCoy Stephenson
"""The API's writes: uploading a version and choosing the current one."""

import json
from urllib.parse import parse_qs

from arcade import hosting


class Uploads(object):
    """PUT .../versions/<version> and POST .../current, with a game's token."""

    def __init__(self, arcade):
        self.arcade = arcade

    def upload(self, x, slug, version):
        game = self._authorise(x, slug)
        if game is None:
            return
        rejected = self.arcade.hosting.checkVersion(version)
        if rejected is not None:
            x.drain()
            x.json(rejected.status, {"error": rejected.error})
            return
        length = x.contentLength()
        if length is None:
            x.close_connection = True
            x.json(411, {"error": "Content-Length is required"})
            return
        if length > self.arcade.config.maxUploadBytes:
            x.close_connection = True
            x.json(413, {"error": "uploads are capped at %d bytes" % self.arcade.config.maxUploadBytes})
            return
        data = x.rfile.read(length)
        activate = parse_qs(x.query()).get("activate", ["true"])[0] != "false"
        self._answer(x, self.arcade.hosting.deploy(game, version, data, activate, length))

    def rollback(self, x, slug):
        game = self._authorise(x, slug)
        if game is None:
            return
        length = x.contentLength() or 0
        if length > 4096:
            x.close_connection = True
            x.json(413, {"error": "body too large"})
            return
        try:
            payload = json.loads(x.rfile.read(length) or b"{}")
            version = payload["version"]
            if not isinstance(version, str):
                raise TypeError
        except (ValueError, KeyError, TypeError, RecursionError):
            x.json(400, {"error": 'expected a JSON body {"version": "<version>"}'})
            return
        self._answer(x, self.arcade.hosting.rollback(game, version))

    def _authorise(self, x, slug):
        """The Game if the bearer token is right for it; otherwise None,
        with the error already sent."""
        game = self.arcade.hosting.authorise(slug, x.headers.get("Authorization"))
        if isinstance(game, hosting.Denied):
            x.drain()
            x.json(game.status, {"error": game.error})
            return None
        return game

    def _answer(self, x, outcome):
        if isinstance(outcome, hosting.Deployed):
            x.json(outcome.status, self.arcade.hosting.describe(outcome.game))
        else:
            x.json(outcome.status, {"error": outcome.error})
