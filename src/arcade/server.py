# @author Daniel McCoy Stephenson
"""The arcade HTTP server (RFC 0006 §4).

One process answers two kinds of host:

  play.<base>               the upload API, and / a page listing every game
                            (or, with ARCADE_LANDING_MODE=redirect, a 302 to
                            the portal), /version.json: the running arcade's
                            own version, {"version": "<x.y.z>"}, and the
                            landing page's /robots.txt and /og.png
  play.<base>/random        a 302 to one deployed game, at random among the
                            ones the query's filters allow (to the list
                            when none is deployed)
  play.<base>/halloween     the landing page for one theme tag (landing.THEMES)
  play.<base>/hall/         the walkable hall (arcade.hall)
  <slug>.play.<base>        a game, served the way tak.web.serve serves one
  <alias>                   a game's old hostname (registry `aliases`)

and a third, internal one: ARCADE_INTERNAL_HOST answers /traefik/dynamic.json,
the routers Traefik polls (arcade.routers). /healthz answers on every host.

Game routes mirror tak.web.serve exactly, so a page built for a per-game
container works unchanged here:

  /  /play  /play/  /index.html  -> the current version's index.html
  /web/game.zip  /web/version.txt
  /tak/<asset>                   -> from the current version's own game.zip
  everything else                -> 404

A `static` game (RFC 0012) is served as a tree of files instead: / and any
path ending in / serve that directory's index.html.

Every response - errors included - carries the three Cross-Origin headers the
kit requires; without them the page is not cross-origin isolated and
SharedArrayBuffer does not exist. The two exceptions, which carry none of the
three, are a `static` game with isolation off and the hall's page without
?isolated=1 (a plain page can frame games that an isolated one cannot).
"""

import datetime
import hashlib
import http.server
import json
import os
import random
import re
import shutil
import sys
import tempfile
from urllib.parse import parse_qs, unquote, urlparse

from arcade import __version__, activity, bundle, filters, hall, hosting, landing, pages, precompress, pygbag, remote, routers, visits, walks
from arcade.hosting import page_hook

INDEX_PATHS = ("/", "/play", "/play/", "/index.html")
WEB_FILES = {"/web/game.zip": "game.zip", "/web/version.txt": "version.txt"}
ISOLATION_HEADERS = (
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Embedder-Policy", "require-corp"),
    # cross-origin, not same-origin: the portal (another origin) embeds games
    # in an iframe, and a cross-origin-isolated parent may only load a child
    # document whose CORP allows it. Measured in Chromium: with same-origin
    # the embedded tak game is blocked; with cross-origin it boots isolated.
    # Every file here is public, so letting other origins load them costs
    # nothing; COOP and COEP, which give the game its isolation, are unchanged.
    ("Cross-Origin-Resource-Policy", "cross-origin"),
)
LANDING_MODES = ("page", "redirect")
REAL_PLAY_PATH = page_hook.ROUTE + "real-play"
MAX_REPORT_BYTES = 1024  # the script sends no body
MAX_REAL_VISITS = 20000  # a day, about 2 MB; beyond it real plays are not counted
DEFAULT_MAX_UPLOAD_BYTES = 64 * 1024 * 1024
_FETCHED = re.compile(r"^fetched/([a-z0-9][a-z0-9-]{0,62})\.jpg$")
_API_GAME = re.compile(r"^/api/games/([a-z0-9-]+)$")
_API_VERSION = re.compile(r"^/api/games/([a-z0-9-]+)/versions/([^/]+)$")
_API_CURRENT = re.compile(r"^/api/games/([a-z0-9-]+)/current$")
_API_BUNDLE = re.compile(r"^/api/games/([a-z0-9-]+)/bundle$")

# The Content-Types arcade adds to mimetypes (.wasm, .js, .data, ...) are
# registered in arcade.precompress, which the store shares.


_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def byteRange(header, size):
    """The (first, last) byte a Range header asks for, both inclusive; None to
    send the whole file (no header, or one this does not handle: several
    ranges, another unit); "unsatisfiable" when it starts past the end."""
    m = _RANGE.match((header or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        # The last N bytes.
        n = int(m.group(2))
        if n == 0:
            return "unsatisfiable"
        return (max(0, size - n), size - 1) if size else "unsatisfiable"
    start = int(m.group(1))
    if start >= size:
        return "unsatisfiable"
    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    if end < start:
        return None
    return (start, end)


def log(message):
    print("[arcade] %s" % message, file=sys.stderr, flush=True)


class Config(object):
    """Everything the server needs, normally read from the environment."""

    def __init__(
        self,
        domain,
        dataDirectory,
        registryPath,
        landingUrl,
        maxUploadBytes=DEFAULT_MAX_UPLOAD_BYTES,
        keep=5,
        internalHost="arcade",
        traefikService="arcade@docker",
        traefikMiddlewares=("secure-headers@file",),
        landingMode="page",
        hallEmbed="off",
        remoteFetch="off",
        pageHook="on",
        pygbagDir="",
    ):
        self.domain = domain.lower().strip(".")
        self.dataDirectory = dataDirectory
        self.registryPath = registryPath
        # The portal: where `/` redirects in "redirect" mode, and what the
        # landing page's "Browse all games" links to in "page" mode.
        self.landingUrl = landingUrl
        landingMode = (landingMode or "page").strip().lower()
        if landingMode not in LANDING_MODES:
            raise ValueError("ARCADE_LANDING_MODE must be one of %s, not %r" % ("/".join(LANDING_MODES), landingMode))
        self.landingMode = landingMode
        hallEmbed = (hallEmbed or "off").strip().lower()
        if hallEmbed not in hall.EMBED_MODES:
            raise ValueError("ARCADE_HALL_EMBED must be on or off, not %r" % hallEmbed)
        # on: the hall plays a game in a frame over itself. Every game's host
        # must then let play.<base> frame it (the gateway's frame-ancestors).
        self.hallEmbed = hallEmbed == "on"
        # on: look up trailer stills and release notes in the background
        # (arcade.remote). Off by default here, so a test never reaches the
        # network; ARCADE_REMOTE defaults to on.
        remoteFetch = (remoteFetch or "off").strip().lower()
        if remoteFetch not in ("on", "off"):
            raise ValueError("ARCADE_REMOTE must be on or off, not %r" % remoteFetch)
        self.remoteFetch = remoteFetch == "on"
        # on: add arcade's scripts to game index pages (hosting.page_hook) and
        # answer their routes; off serves every page as stored.
        pageHook = (pageHook or "on").strip().lower()
        if pageHook not in ("on", "off"):
            raise ValueError("ARCADE_PAGE_HOOK must be on or off, not %r" % pageHook)
        self.pageHook = pageHook == "on"
        # arcade's copy of the Pygame runtime (arcade.pygbag); empty: none.
        self.pygbagDir = pygbagDir
        self.maxUploadBytes = maxUploadBytes
        self.keep = keep
        # The name other containers reach arcade by. Only a request addressed
        # to it may read /traefik/dynamic.json; no public router sends that Host.
        self.internalHost = internalHost.lower()
        self.traefikService = traefikService
        self.traefikMiddlewares = tuple(traefikMiddlewares)

    @classmethod
    def fromEnvironment(cls, environ=None):
        environ = os.environ if environ is None else environ
        return cls(
            domain=environ.get("ARCADE_DOMAIN", "play.danielstephenson.dev"),
            dataDirectory=environ.get("ARCADE_DATA", "/data"),
            registryPath=environ.get("ARCADE_REGISTRY", "/config/games.yaml"),
            landingUrl=environ.get("ARCADE_LANDING_URL", "https://danielstephenson.dev/play"),
            landingMode=environ.get("ARCADE_LANDING_MODE", "page"),
            hallEmbed=environ.get("ARCADE_HALL_EMBED", "off"),
            remoteFetch=environ.get("ARCADE_REMOTE", "on"),
            pageHook=environ.get("ARCADE_PAGE_HOOK", "on"),
            pygbagDir=environ.get("ARCADE_PYGBAG", ""),
            maxUploadBytes=int(environ.get("ARCADE_MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES)),
            keep=int(environ.get("ARCADE_KEEP_VERSIONS", "5")),
            internalHost=environ.get("ARCADE_INTERNAL_HOST", "arcade"),
            traefikService=environ.get("ARCADE_TRAEFIK_SERVICE", "arcade@docker"),
            traefikMiddlewares=tuple(
                name.strip()
                for name in environ.get("ARCADE_TRAEFIK_MIDDLEWARES", "secure-headers@file").split(",")
                if name.strip()
            ),
        )


class Arcade(object):
    """The state one server process shares across requests: the hosting core
    (arcade.hosting) and what the hall and the file server keep beside it."""

    def __init__(self, config, reporter=None):
        self.config = config
        # The caller's choice: None when trace is off (arcade.__main__).
        self.reporter = reporter
        # Which visitors have already played each game today: keyed hashes in
        # memory only, forgotten at midnight UTC (arcade.visits).
        self.visits = visits.Visits()
        # The same rule for real plays, in its own set so they cannot use up
        # the page plays' room.
        self.realVisits = visits.Visits(maxKeys=MAX_REAL_VISITS)
        # arcade's copy of the Pygame runtime, if it has one.
        self.pygbag = pygbag.Runtime(config.pygbagDir, "https://%s" % config.domain)
        # Index pages with the page hook applied, and the hook's scripts.
        self.pages = pages.Pages(runtime=self.pygbag)
        self.scripts = pages.scripts()
        # Trailer stills and release notes, fetched in the background and
        # kept beside the games (a dot name, so never a slug).
        self.remote = remote.Remote(os.path.join(config.dataDirectory, ".remote"), enabled=config.remoteFetch)
        # Builds the registry first (a bad games.yaml raises here), then the store.
        service = hosting.Service(
            config, notes=self.remote, visits=self.visits, realVisits=self.realVisits, log=log, reporter=reporter
        )
        self.hosting = service.core
        # The games.yaml adapter itself: tests call refresh() on it after
        # rewriting the file.
        self.registry = service.catalog
        self.store = service.store
        # Versions stored before arcade wrote .gz siblings get theirs the
        # first time each file is asked for, one file at a time.
        self.backfill = precompress.Backfill()
        # Walk replays (RFC 0030 §3, opt-in in the hall): kept per UTC day
        # beside the games (a dot name, so never a slug); the layouts a walk
        # may name, and the per-client rate limit, in memory only.
        self.walks = walks.Walks(os.path.join(config.dataDirectory, ".hall-walks"))
        self.layouts = walks.Layouts()
        self.walkLimit = walks.RateLimit()

    def fetchedPoster(self, slug, urls):
        """The hall URL of a cabinet's fetched trailer still, or None (arcade.remote)."""
        path = self.remote.poster(slug, urls)
        if path is None:
            return None
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            return None
        return "fetched/%s.jpg?v=%x" % (slug, stamp)


def makeHandler(arcade):
    config = arcade.config

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "arcade/" + __version__
        sys_version = ""
        protocol_version = "HTTP/1.1"

        # --- plumbing -------------------------------------------------------

        def _host(self):
            host = (self.headers.get("Host") or "").strip().lower()
            if host.startswith("["):
                return host
            return host.split(":", 1)[0].rstrip(".")

        # Per response: a static game with isolation off sends no
        # Cross-Origin headers (RFC 0012); everything else does.
        isolate = True
        # Per response: the game's canonical page, sent as a Link header on
        # HTML so search engines index one address for it, not every host.
        canonical = None

        def end_headers(self):
            if self.isolate:
                for name, value in ISOLATION_HEADERS:
                    self.send_header(name, value)
            super().end_headers()

        def _send(self, status, body=b"", contentType="text/plain; charset=utf-8", headers=()):
            self.send_response(status)
            self.send_header("Content-Type", contentType)
            self.send_header("Content-Length", str(len(body)))
            for name, value in headers:
                self.send_header(name, value)
            if self.canonical and contentType.startswith("text/html"):
                self.send_header("Link", '<%s>; rel="canonical"' % self.canonical)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _text(self, status, message):
            self._send(status, (message + "\n").encode("utf-8"))

        def _notFound(self, message, heading="Page not found", plain=None):
            """A 404 a person may be looking at: a page with a way back when
            the request is a browser's (it accepts HTML), otherwise the plain
            line (or `plain`, a JSON body) that scripts and asset loads get."""
            if "text/html" in (self.headers.get("Accept") or ""):
                home = "/" if self._host() == config.domain else "https://%s/" % config.domain
                self._send(
                    404,
                    landing.errorPage(heading, message, home),
                    "text/html; charset=utf-8",
                    headers=(
                        ("Content-Security-Policy", landing.ERROR_CSP),
                        ("X-Content-Type-Options", "nosniff"),
                        ("Cache-Control", "no-cache"),
                        ("Vary", "Accept"),
                    ),
                )
            elif plain is not None:
                self._json(404, plain)
            else:
                self._text(404, message)

        def _json(self, status, payload, public=False, cache=None):
            body = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
            # Public reads (the game list, with play counts) may be fetched by
            # the portal from another origin; writes never are.
            headers = (("Access-Control-Allow-Origin", "*"),) if public else ()
            if cache:
                headers += (("Cache-Control", cache),)
            self._send(status, body, "application/json", headers)

        def log_message(self, *args):
            pass  # the API logs what matters itself; game traffic is not logged

        def _path(self):
            return unquote(urlparse(self.path).path)

        # --- verbs ----------------------------------------------------------

        def do_GET(self):
            self._dispatch(read=True)

        def do_HEAD(self):
            self._dispatch(read=True)

        def do_PUT(self):
            self._dispatch(read=False)

        def do_POST(self):
            self._dispatch(read=False)

        def _dispatch(self, read):
            # Reset every request: one handler serves a whole keep-alive
            # connection, and a proxy may reuse it across hosts.
            self.isolate = True
            self.canonical = None
            path = self._path()
            if path == "/healthz" and read:
                self._text(200, "ok")
                return
            host = self._host()
            if host == config.internalHost:
                if read and path == "/traefik/dynamic.json":
                    document = routers.providerDocument(
                        arcade.hosting.games(),
                        config.domain,
                        service=config.traefikService,
                        middlewares=config.traefikMiddlewares,
                    )
                    self._json(200, document)
                else:
                    if not read:
                        self._drain()
                    self._text(404, "Not found")
                return
            if host == config.domain:
                self._api(path, read)
                return
            # Past here nothing reads a request body, so a POST or PUT is
            # refused - but its body is still read first. Left unread on a
            # kept-alive connection, it would be parsed as the start of the
            # proxy's next request, and that request answered 501 (a game
            # beaconing to its own origin broke the clip loaded after it).
            game = arcade.hosting.gameForHost(host)
            if game is None:
                if not read:
                    self._drain()
                self._notFound("No game is served at this address.", "No game here")
                return
            if config.pageHook and path.startswith(page_hook.ROUTE) and self._hook(game, path, read):
                return
            if not read:
                self._drain()
                self._text(405, "Games are read-only; uploads go to https://%s/api/" % config.domain)
                return
            self._game(game, path)

        # --- the page hook --------------------------------------------------

        def _hook(self, game, path, read):
            """Answer one of arcade's own names on a game's host: a script of
            the page hook, or a real-play report. False for any other path."""
            self.isolate = game.isolation
            if read and path in arcade.scripts:
                data, etag = arcade.scripts[path]
                self._cached(data, "text/javascript; charset=utf-8", etag)
                return True
            if self.command == "POST" and path == REAL_PLAY_PATH:
                self._realPlay(game)
                return True
            return False

        def _realPlay(self, game):
            # Which game comes from the host; the body is only discarded.
            length = self._contentLength() or 0
            if length > MAX_REPORT_BYTES or self.headers.get("Transfer-Encoding"):
                self.close_connection = True
                self._send(413, headers=(("Connection", "close"),))
                return
            self._drain()
            if arcade.store.current(game.slug) is None:
                self._text(404, "Not found")
                return
            self.send_response(204)
            self.end_headers()
            arcade.hosting.realPlayed(game.slug, self.headers.get("User-Agent"), self._client())

        def _index(self, game, stored, etag):
            """The game's index page: with the page hook when that is on and
            the page can take it, otherwise the stored file like any other."""
            contentType = "text/html; charset=utf-8"
            page = arcade.pages.hooked(game, stored) if config.pageHook else None
            if page is None:
                return self._stream(stored, contentType, etag)
            body = page.body
            tag = "%s-h%s" % (etag[:-1], page.digest)
            headers = [("Vary", "Accept-Encoding")]
            weights = precompress.parseAcceptEncoding(self.headers.get("Accept-Encoding"))
            if precompress.acceptable(weights, "gzip") > 0:
                body = page.gzipped
                tag += "-gz"
                headers.append(("Content-Encoding", "gzip"))
            tag += '"'
            headers += [("ETag", tag), ("Cache-Control", "no-cache")]
            if self.headers.get("If-None-Match") == tag:
                self._notModified(headers)
            else:
                self._send(200, body, contentType, headers)
            return True

        # --- games ----------------------------------------------------------

        def _game(self, game, path):
            self.isolate = game.isolation
            self.canonical = game.canonical
            version = arcade.store.current(game.slug)
            if version is None:
                self._notFound("%s has not been deployed yet." % game.title, "Coming soon")
                return
            if game.kind == "static":
                self._static(game, version, path)
                return
            if path in INDEX_PATHS:
                stored = arcade.store.filePath(game.slug, version, "index.html")
                self._index(game, stored, '"%s-index.html"' % version)
                if self.command == "GET":
                    arcade.hosting.played(game.slug, self.headers.get("User-Agent"), self._client())
                return
            if path in WEB_FILES:
                name = WEB_FILES[path]
                contentType = "application/zip" if name == "game.zip" else "text/plain; charset=utf-8"
                self._file(game.slug, version, name, contentType)
                return
            if path.startswith("/tak/"):
                name = path[len("/tak/") :]
                data = bundle.readAsset(arcade.store.filePath(game.slug, version, "game.zip"), name)
                if data is None:
                    self._text(404, "Not found")
                    return
                contentType = precompress.guessType(name)
                self._cached(data, contentType, '"%s-%s"' % (version, name))
                return
            self._notFound("Not found")

        def _static(self, game, version, path):
            relative = path.lstrip("/")
            if relative == "" or relative.endswith("/"):
                relative += "index.html"
            stored = arcade.store.sitePath(game.slug, version, relative)
            if stored is None:
                self._notFound("Not found")
                return
            contentType = precompress.guessType(relative)
            if contentType.startswith("text/") and "charset" not in contentType:
                contentType += "; charset=utf-8"
            # The path is hashed, not quoted: a file name may hold a quote or
            # characters a Latin-1 header cannot carry.
            tag = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:16]
            etag = '"%s-%s"' % (version, tag)
            if relative == "index.html":
                sent = self._index(game, stored, etag)
            else:
                sent = self._stream(stored, contentType, etag)
            if not sent:
                return
            if relative == "index.html" and self.command == "GET":
                arcade.hosting.played(game.slug, self.headers.get("User-Agent"), self._client())

        def _file(self, slug, version, name, contentType):
            self._stream(arcade.store.filePath(slug, version, name), contentType, '"%s-%s"' % (version, name))

        def _stream(self, path, contentType, etag, extra=(), backfill=True, ranges=False, cache="no-cache"):
            """Send a stored file - or its .br/.gz sibling, if the client
            accepts it - in chunks, never read whole. False if it is missing
            (a 404 has been sent). With `ranges`, an uncompressed file also
            answers a single byte range (Safari plays a video only from a
            server that does: the hall's trailer clips)."""
            canCompress = precompress.compressible(contentType)
            # The hall's files ship in the image, read-only: their .gz copies
            # are made by hall3d/build.sh, never at run time.
            if backfill and canCompress and precompress.needsGzip(path, contentType):
                arcade.backfill.request(path)
            chosen, encoding = precompress.choose(path, self.headers.get("Accept-Encoding"))
            try:
                served = open(chosen, "rb")
            except OSError:
                if encoding is None:
                    self._text(404, "Not found")
                    return False
                # The variant vanished between the check and the open.
                chosen, encoding = path, None
                try:
                    served = open(chosen, "rb")
                except OSError:
                    self._text(404, "Not found")
                    return False
            with served:
                size = os.fstat(served.fileno()).st_size
                headers = []
                if encoding is not None:
                    # Each variant is its own representation, so its own tag.
                    etag = etag[:-1] + ("-br" if encoding == "br" else "-gz") + '"'
                    headers.append(("Content-Encoding", encoding))
                if canCompress or encoding is not None or self._hasVariant(path):
                    headers.append(("Vary", "Accept-Encoding"))
                headers += [("ETag", etag), ("Cache-Control", cache)]
                headers += list(extra)
                if self.headers.get("If-None-Match") == etag:
                    self._notModified(headers)
                    return True
                span = None
                if ranges and encoding is None:
                    headers.append(("Accept-Ranges", "bytes"))
                    span = byteRange(self.headers.get("Range"), size)
                    if span == "unsatisfiable":
                        self.send_response(416)
                        self.send_header("Content-Range", "bytes */%d" % size)
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return True
                if span:
                    start, end = span
                    served.seek(start)
                    self.send_response(206)
                    self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
                    size = end - start + 1
                else:
                    self.send_response(200)
                self.send_header("Content-Type", contentType)
                self.send_header("Content-Length", str(size))
                for name, value in headers:
                    self.send_header(name, value)
                if self.canonical and contentType.startswith("text/html"):
                    self.send_header("Link", '<%s>; rel="canonical"' % self.canonical)
                self.end_headers()
                if self.command != "HEAD":
                    left = size
                    while left > 0:
                        chunk = served.read(min(precompress.CHUNK_BYTES, left))
                        if not chunk:
                            break
                        left -= len(chunk)
                        self.wfile.write(chunk)
            return True

        @staticmethod
        def _hasVariant(path):
            return any(os.path.isfile(path + suffix) for _, suffix in precompress.ENCODINGS)

        def _notModified(self, headers):
            self.send_response(304)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _cached(self, data, contentType, etag):
            # The URLs are not versioned, so every response is revalidated;
            # the ETag makes an unchanged file a 304 instead of a download.
            headers = (("ETag", etag), ("Cache-Control", "no-cache"))
            if self.headers.get("If-None-Match") == etag:
                self._notModified(headers)
                return
            self._send(200, data, contentType, headers)

        def _pygbag(self, name):
            """One file of the Pygame runtime, for any game's page. A file or
            package arcade does not hold is still where it always was."""
            runtime = arcade.pygbag
            anyone = ("Access-Control-Allow-Origin", "*")
            if not runtime.holds(name):
                elsewhere = runtime.elsewhere(name)
                if elsewhere is None:
                    self._text(404, "Not found")
                else:
                    self._send(302, headers=(anyone, ("Location", elsewhere)))
                return
            contentType, cache = runtime.contentType(name), runtime.cacheControl(name)
            if name == pygbag.STARTUP:
                self._send(200, runtime.startup(), contentType, (anyone, ("Cache-Control", cache)))
                return
            self._stream(
                runtime.path(name),
                contentType,
                runtime.etag(name),
                extra=(anyone,),
                backfill=False,
                ranges=True,
                cache=cache,
            )

        # --- API ------------------------------------------------------------

        def _api(self, path, read):
            if read and path in ("/", "/index.html"):
                self._landing()
                return
            if read and path.startswith("/") and path.strip("/") in landing.THEMES:
                # /halloween: the landing page for one theme tag (?tag=halloween), in its colours.
                self._landing(theme=path.strip("/"))
                return
            if read and path == "/version.json":
                self._version()
                return
            if read and path == "/random":
                self._random()
                return
            if read and (path == "/hall" or path.startswith("/hall/")):
                self._hall(path)
                return
            if read and path.startswith(pygbag.ROUTE):
                self._pygbag(path[len(pygbag.ROUTE) :])
                return
            if read and path == "/robots.txt":
                # API host only, like /version.json: on a game's host the path
                # belongs to the game.
                self._send(200, landing.ROBOTS.encode("utf-8"), headers=(("Cache-Control", "public, max-age=3600"),))
                return
            if read and path == landing.OG_IMAGE_PATH:
                # The landing page's share card. API host only, like robots.txt:
                # on a game's host the path belongs to the game.
                headers = (("Cache-Control", "public, max-age=86400"),)
                self._send(200, landing.ogImage(), "image/png", headers=headers)
                return
            if read and path == "/api/games":
                # ?tag=, ?org=, ?engine=, ?q= narrow the list and ?sort= orders it, as on the landing page.
                chosen = filters.Filter.parse(urlparse(self.path).query)
                described = [self._describe(game) for game in arcade.hosting.games()]
                if chosen.active:
                    described = [game for game in described if chosen.matches(game)]
                if chosen.sort != "name":
                    described = chosen.order(described)
                self._json(200, {"games": described}, public=True)
                return
            if read and path == "/api/activity":
                # The hall's ghosts: a 0..4 level per game, never a count (RFC 0030 §2.2).
                doc = activity.document(
                    [game.slug for game in arcade.hosting.games()],
                    lambda slug: arcade.store.recentPlays(slug, activity.WINDOW_DAYS),
                )
                body = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
                maxAge = activity.maxAge(datetime.datetime.now(datetime.timezone.utc))
                headers = (
                    ("Access-Control-Allow-Origin", "*"),
                    ("Cache-Control", "public, max-age=%d" % maxAge),
                )
                self._send(200, body, "application/json", headers=headers)
                return
            if path == "/api/walks" and self.command == "POST":
                self._leaveWalk()
                return
            if read and path == "/api/walks/today":
                self._json(200, {"dt": walks.DT, "walks": arcade.walks.sample()}, cache="public, max-age=60")
                return
            match = _API_GAME.match(path)
            if match and read:
                game = arcade.hosting.games().get(match.group(1))
                if game is None:
                    self._json(404, {"error": "no such game"})
                    return
                self._json(200, self._describe(game), public=True)
                return
            match = _API_BUNDLE.match(path)
            if match and read:
                self._bundle(match.group(1))
                return
            match = _API_VERSION.match(path)
            if match and self.command == "PUT":
                self._upload(match.group(1), match.group(2))
                return
            match = _API_CURRENT.match(path)
            if match and self.command == "POST":
                self._rollback(match.group(1))
                return
            if read and not path.startswith("/api/"):
                self._notFound("There is no page at this address.", plain={"error": "not found"})
                return
            self._json(404, {"error": "not found"})

        # --- the walkable hall -------------------------------------------

        def _hall(self, path):
            query = urlparse(self.path).query
            if path == "/hall":
                # Relative URLs in the page resolve under /hall/.
                self._send(301, b"", headers=(("Location", "/hall/" + ("?" + query if query else "")),))
                return
            name = path[len("/hall/") :]
            if name in ("", "index.html"):
                # Cross-origin isolated only when asked (?isolated=1): an
                # isolated hall can frame a tak or Roam build, which needs
                # SharedArrayBuffer; a plain one can frame every other game.
                params = parse_qs(query)
                self.isolate = params.get("isolated", [""])[0] == "1"
                # A link to one cabinet (?at=<slug>) unfurls with that game's
                # title and card; anything else with the hall's.
                game = arcade.hosting.games().get(params.get("at", [""])[0])
                body = hall.page(config.domain, game.slug, game.title) if game else hall.page(config.domain)
                tag = '"hall-page-%s-%s"' % (
                    hashlib.sha256(body).hexdigest()[:16],
                    "iso" if self.isolate else "plain",
                )
                headers = (
                    ("ETag", tag),
                    ("Cache-Control", "no-cache"),
                    ("Content-Security-Policy", hall.csp(config.domain)),
                    ("X-Content-Type-Options", "nosniff"),
                    ("Referrer-Policy", "strict-origin-when-cross-origin"),
                )
                if self.headers.get("If-None-Match") == tag:
                    self._notModified(headers)
                    return
                self._send(200, body, "text/html; charset=utf-8", headers=headers)
                return
            if name == "layout.json":
                registry = arcade.hosting.games()
                games = [self._describe(game) for game in registry]
                # ?season=halloween (or none) shows a season's decor on any date, for testing.
                season = parse_qs(query).get("season", [None])[0]
                # ?tag=halloween (and org, engine): the cabinets that match stay lit, the rest go dark.
                doc = hall.served_layout(
                    games,
                    config.hallEmbed,
                    season=season,
                    chosen=filters.Filter.parse(query),
                    fetched=arcade.fetchedPoster,
                )
                if season is None:
                    # A walk left in this hall is clamped against this room (a
                    # filter moves nothing; ?season= is for testing only).
                    arcade.layouts.remember(doc)
                body = (json.dumps(doc, indent=1) + "\n").encode("utf-8")
                self._send(200, body, "application/json", headers=(("Cache-Control", "no-cache"),))
                return
            fetched = _FETCHED.match(name)
            if fetched:
                # A trailer still arcade fetched itself (arcade.remote), for a
                # cabinet with no poster in hall_assets/posters/.
                stored = os.path.join(arcade.remote.root, "posters", fetched.group(1) + ".jpg")
                if not os.path.isfile(stored):
                    self._text(404, "Not found")
                    return
                self._stream(stored, "image/jpeg", '"%s"' % hall.etag(stored), backfill=False)
                return
            stored = hall.asset_path(name)
            if stored is None:
                self._text(404, "Not found")
                return
            self._stream(stored, precompress.guessType(name), '"%s"' % hall.etag(stored), backfill=False, ranges=True)

        # --- walk replays (RFC 0030 §3) ----------------------------------

        def _client(self):
            # Behind Traefik the client is the last address it appended; held
            # only by the walk rate limit and the once-a-day play check,
            # hashed, in memory (arcade.walks, arcade.visits).
            forwarded = [a.strip() for a in (self.headers.get("X-Forwarded-For") or "").split(",") if a.strip()]
            return forwarded[-1] if forwarded else self.client_address[0]

        def _currentLayout(self):
            games = [self._describe(game) for game in arcade.hosting.games()]
            return hall.served_layout(games, config.hallEmbed, fetched=arcade.fetchedPoster)

        def _leaveWalk(self):
            length = self._contentLength()
            if length is None:
                self.close_connection = True
                self._json(411, {"error": "Content-Length is required"})
                return
            if length > walks.MAX_BODY:
                self.close_connection = True
                self._json(413, {"error": "a walk is at most %d bytes" % walks.MAX_BODY})
                return
            data = self.rfile.read(length)
            try:
                payload = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError):
                self._json(400, {"error": "expected a JSON walk"})
                return
            key = payload.get("layout") if isinstance(payload, dict) else None
            if isinstance(key, str) and arcade.layouts.get(key) is None:
                # Not served since this process started: today's hall may be it.
                arcade.layouts.remember(self._currentLayout())
            try:
                walk = walks.clean(payload, arcade.layouts)
            except walks.Refused as e:
                self._json(400, {"error": str(e)})
                return
            if not arcade.walkLimit.allow(self._client()):
                self._json(429, {"error": "one walk per visitor every %d minutes" % (walks.RATE_WINDOW // 60)})
                return
            try:
                arcade.walks.add(walk)
            except OSError as e:
                log("could not keep a walk: %s" % e)
                self._json(503, {"error": "the walk could not be kept"})
                return
            self._json(202, {"kept": True})

        def _version(self):
            # The version of the code this process is running, so a deploy can
            # be verified by the version it reports. Only on the API host: on a
            # game's host /version.json belongs to the game (a static site may
            # ship its own), so it is never answered there.
            body = json.dumps({"version": __version__}).encode("utf-8")
            self._send(200, body, "application/json", headers=(("Cache-Control", "no-store"),))

        def _landing(self, theme=None):
            if config.landingMode == "redirect" and theme is None:
                self._send(302, b"", headers=(("Location", config.landingUrl),))
                return
            body = landing.render(
                arcade.hosting.games(),
                config.domain,
                config.landingUrl,
                deployed=lambda slug: arcade.store.current(slug) is not None,
                plays=arcade.store.plays,
                added=lambda game: hosting.addedOf(game, arcade.store),
                query=urlparse(self.path).query,
                theme=theme,
                weekly=lambda slug: arcade.store.recentPlays(slug, activity.WINDOW_DAYS),
                notes=arcade.hosting.notesFor,
            )
            self._send(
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

        def _random(self):
            """A 302 to one deployed game, picked at random among those the
            query's chips allow (/random?tag=halloween): the landing page's
            "Random game" without script. Back to the list if none is live."""
            chosen = filters.Filter.parse(urlparse(self.path).query)
            pool = []
            for game in arcade.hosting.games():
                if arcade.store.current(game.slug) is None:
                    continue
                if chosen.active and not chosen.matches(self._describe(game)):
                    continue
                pool.append(game)
            if pool:
                location = "https://%s.%s/" % (random.choice(pool).slug, config.domain)
            else:
                location = "/" + ("?" + chosen.query() if chosen.query() else "")
            self._send(302, b"", headers=(("Location", location), ("Cache-Control", "no-store")))

        def _bundle(self, slug):
            """The live version's files as one uncompressed tar, so a game can be kept
            and played offline: what was uploaded, less arcade's own bookkeeping and
            the gzip siblings it wrote. Public, like the game itself; not a play."""
            game = arcade.hosting.games().get(slug)
            version = arcade.store.current(slug) if game else None
            if version is None:
                self._json(404, {"error": "no such game" if game is None else "not deployed yet"})
                return
            with tempfile.TemporaryFile() as spool:
                bundle.writeTar(arcade.store.versionDirectory(slug, version), spool)
                size = spool.tell()
                spool.seek(0)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-tar")
                self.send_header("Content-Length", str(size))
                self.send_header("Content-Disposition", 'attachment; filename="%s-%s.tar"' % (slug, version))
                self.send_header("X-Arcade-Version", version)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                if self.command != "HEAD":
                    shutil.copyfileobj(spool, self.wfile)

        def _describe(self, game):
            return arcade.hosting.describe(game)

        def _authorise(self, slug):
            """The Game if the bearer token is right for it; otherwise None,
            with the error already sent."""
            game = arcade.hosting.authorise(slug, self.headers.get("Authorization"))
            if isinstance(game, hosting.Denied):
                self._drain()
                self._json(game.status, {"error": game.error})
                return None
            return game

        def _drain(self):
            # Read (and discard) a small body so the connection stays usable;
            # a large one is not worth reading - close instead.
            length = self._contentLength()
            if length is not None and 0 < length <= 1024 * 1024:
                self.rfile.read(length)
            elif length:
                self.close_connection = True

        def _contentLength(self):
            """The body's length, or None if there is no usable one. A value
            that is there but unusable leaves the end of the body unknown, so
            the connection cannot carry another request."""
            value = self.headers.get("Content-Length")
            if value is None:
                return None
            try:
                length = int(value)
            except ValueError:
                length = -1
            if length < 0:
                self.close_connection = True
                return None
            return length

        def _upload(self, slug, version):
            game = self._authorise(slug)
            if game is None:
                return
            rejected = arcade.hosting.checkVersion(version)
            if rejected is not None:
                self._drain()
                self._json(rejected.status, {"error": rejected.error})
                return
            length = self._contentLength()
            if length is None:
                self.close_connection = True
                self._json(411, {"error": "Content-Length is required"})
                return
            if length > config.maxUploadBytes:
                self.close_connection = True
                self._json(413, {"error": "uploads are capped at %d bytes" % config.maxUploadBytes})
                return
            data = self.rfile.read(length)
            activate = parse_qs(urlparse(self.path).query).get("activate", ["true"])[0] != "false"
            self._answer(arcade.hosting.deploy(game, version, data, activate, length))

        def _rollback(self, slug):
            game = self._authorise(slug)
            if game is None:
                return
            length = self._contentLength() or 0
            if length > 4096:
                self.close_connection = True
                self._json(413, {"error": "body too large"})
                return
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
                version = payload["version"]
                if not isinstance(version, str):
                    raise TypeError
            except (ValueError, KeyError, TypeError, RecursionError):
                self._json(400, {"error": 'expected a JSON body {"version": "<version>"}'})
                return
            self._answer(arcade.hosting.rollback(game, version))

        def _answer(self, outcome):
            if isinstance(outcome, hosting.Deployed):
                self._json(outcome.status, self._describe(outcome.game))
            else:
                self._json(outcome.status, {"error": outcome.error})

    return Handler


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def makeServer(arcade, host="0.0.0.0", port=8080):
    return Server((host, port), makeHandler(arcade))
