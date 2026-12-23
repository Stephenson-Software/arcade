# @author Daniel McCoy Stephenson
"""A game's own host: its files, and arcade's page hook on its index page."""

import hashlib

from arcade import bundle, precompress
from arcade.hosting import page_hook

INDEX_PATHS = ("/", "/play", "/play/", "/index.html")
WEB_FILES = {"/web/game.zip": "game.zip", "/web/version.txt": "version.txt"}
REAL_PLAY_PATH = page_hook.ROUTE + "real-play"
MAX_REPORT_BYTES = 1024  # the script sends well under 100


class GameSite(object):
    """What a game's host answers."""

    def __init__(self, arcade):
        self.arcade = arcade

    def hook(self, x, game, path, read):
        """Answer one of arcade's own names on a game's host: a script of
        the page hook, or a real-play report. False for any other path."""
        x.isolate = game.isolation
        if read and path in self.arcade.scripts:
            data, etag = self.arcade.scripts[path]
            x.cached(data, "text/javascript; charset=utf-8", etag)
            return True
        if x.command == "POST" and path == REAL_PLAY_PATH:
            self._realPlay(x, game)
            return True
        return False

    def _realPlay(self, x, game):
        # Which game comes from the host; what the body may say is up to the
        # core (arcade.hosting.details). It is a body and not a query so that
        # no proxy's request log holds it beside an address.
        length = x.contentLength() or 0
        if length > MAX_REPORT_BYTES or x.headers.get("Transfer-Encoding"):
            x.close_connection = True
            x.send(413, headers=(("Connection", "close"),))
            return
        report = x.rfile.read(length).decode("ascii", "replace") if length else ""
        if self.arcade.store.current(game.slug) is None:
            x.text(404, "Not found")
            return
        x.send_response(204)
        x.end_headers()
        self.arcade.hosting.realPlayed(game.slug, x.headers.get("User-Agent"), x.client(), report)

    def game(self, x, game, path):
        x.isolate = game.isolation
        x.canonical = game.canonical
        version = self.arcade.store.current(game.slug)
        if version is None:
            x.notFound("%s has not been deployed yet." % game.title, "Coming soon")
            return
        if game.kind == "static":
            self._static(x, game, version, path)
            return
        if path in INDEX_PATHS:
            stored = self.arcade.store.filePath(game.slug, version, "index.html")
            self._index(x, game, stored, '"%s-index.html"' % version)
            if x.command == "GET":
                self.arcade.hosting.played(game.slug, x.headers.get("User-Agent"), x.client())
            return
        if path in WEB_FILES:
            name = WEB_FILES[path]
            contentType = "application/zip" if name == "game.zip" else "text/plain; charset=utf-8"
            self._file(x, game.slug, version, name, contentType)
            return
        if path.startswith("/tak/"):
            name = path[len("/tak/") :]
            data = bundle.readAsset(self.arcade.store.filePath(game.slug, version, "game.zip"), name)
            if data is None:
                x.text(404, "Not found")
                return
            contentType = precompress.guessType(name)
            x.cached(data, contentType, '"%s-%s"' % (version, name))
            return
        x.notFound("Not found")

    def _index(self, x, game, stored, etag):
        """The game's index page: with the page hook when that is on and
        the page can take it, otherwise the stored file like any other."""
        contentType = "text/html; charset=utf-8"
        page = self.arcade.pages.hooked(game, stored) if self.arcade.config.pageHook else None
        if page is None:
            return x.stream(stored, contentType, etag)
        body = page.body
        tag = "%s-h%s" % (etag[:-1], page.digest)
        headers = [("Vary", "Accept-Encoding")]
        weights = precompress.parseAcceptEncoding(x.headers.get("Accept-Encoding"))
        if precompress.acceptable(weights, "gzip") > 0:
            body = page.gzipped
            tag += "-gz"
            headers.append(("Content-Encoding", "gzip"))
        tag += '"'
        headers += [("ETag", tag), ("Cache-Control", "no-cache")]
        if x.headers.get("If-None-Match") == tag:
            x.notModified(headers)
        else:
            x.send(200, body, contentType, headers)
        return True

    def _static(self, x, game, version, path):
        relative = path.lstrip("/")
        if relative == "" or relative.endswith("/"):
            relative += "index.html"
        stored = self.arcade.store.sitePath(game.slug, version, relative)
        if stored is None:
            x.notFound("Not found")
            return
        contentType = precompress.guessType(relative)
        if contentType.startswith("text/") and "charset" not in contentType:
            contentType += "; charset=utf-8"
        # The path is hashed, not quoted: a file name may hold a quote or
        # characters a Latin-1 header cannot carry.
        tag = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16]
        etag = '"%s-%s"' % (version, tag)
        if relative == "index.html":
            sent = self._index(x, game, stored, etag)
        else:
            sent = x.stream(stored, contentType, etag)
        if not sent:
            return
        if relative == "index.html" and x.command == "GET":
            self.arcade.hosting.played(game.slug, x.headers.get("User-Agent"), x.client())

    def _file(self, x, slug, version, name, contentType):
        x.stream(self.arcade.store.filePath(slug, version, name), contentType, '"%s-%s"' % (version, name))
