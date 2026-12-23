# @author Daniel McCoy Stephenson
"""Which area answers which request (arcade.web)."""

import re

from arcade import landing, pygbag, routers
from arcade.hosting import page_hook
from arcade.web.exchange import Exchange
from arcade.web.front import FrontPages
from arcade.web.games import GameSite
from arcade.web.hall import HallPages
from arcade.web.numbers import NumbersPage
from arcade.web.reads import GameReads
from arcade.web.runtime import RuntimeSite
from arcade.web.uploads import Uploads
from arcade.web.walks import WalkReplays

_API_GAME = re.compile(r"^/api/games/([a-z0-9-]+)$")
_API_VERSION = re.compile(r"^/api/games/([a-z0-9-]+)/versions/([^/]+)$")
_API_CURRENT = re.compile(r"^/api/games/([a-z0-9-]+)/current$")
_API_BUNDLE = re.compile(r"^/api/games/([a-z0-9-]+)/bundle$")


class Routes(object):
    """Sends each request to one method of one area. `x` is its Exchange."""

    def __init__(self, arcade):
        self.arcade = arcade
        self.games = GameSite(arcade)
        self.front = FrontPages(arcade)
        self.hall = HallPages(arcade)
        self.numbers = NumbersPage(arcade)
        self.reads = GameReads(arcade)
        self.runtime = RuntimeSite(arcade)
        self.uploads = Uploads(arcade)
        self.walks = WalkReplays(arcade)

    def dispatch(self, x, read):
        x.startResponse()
        path = x.urlPath()
        if path == "/healthz" and read:
            x.text(200, "ok")
            return
        host = x.host()
        if host == self.arcade.config.internalHost:
            self._internal(x, path, read)
            return
        if host == self.arcade.config.domain:
            self._api(x, path, read)
            return
        # Past here nothing reads a request body, so a POST or PUT is
        # refused - but its body is still read first. Left unread on a
        # kept-alive connection, it would be parsed as the start of the
        # proxy's next request, and that request answered 501 (a game
        # beaconing to its own origin broke the clip loaded after it).
        game = self.arcade.hosting.gameForHost(host)
        if game is None:
            if not read:
                x.drain()
            x.notFound("No game is served at this address.", "No game here")
            return
        if (
            self.arcade.config.pageHook
            and path.startswith(page_hook.ROUTE)
            and self.games.hook(x, game, path, read)
        ):
            return
        if not read:
            x.drain()
            x.text(405, "Games are read-only; uploads go to https://%s/api/" % self.arcade.config.domain)
            return
        self.games.game(x, game, path)

    def _internal(self, x, path, read):
        """ARCADE_INTERNAL_HOST: the routers Traefik polls, and the numbers
        page arcade-social asks for."""
        if read and path == "/traefik/dynamic.json":
            document = routers.providerDocument(
                self.arcade.hosting.games(),
                self.arcade.config.domain,
                service=self.arcade.config.traefikService,
                middlewares=self.arcade.config.traefikMiddlewares,
            )
            x.json(200, document)
        elif x.command == "POST" and path == "/numbers":
            self.numbers.page(x)
        else:
            if not read:
                x.drain()
            x.text(404, "Not found")

    def _api(self, x, path, read):
        if read and path in ("/", "/index.html"):
            self.front.landing(x)
            return
        if read and path.startswith("/") and path.strip("/") in landing.THEMES:
            # /halloween: the landing page for one theme tag (?tag=halloween), in its colours.
            self.front.landing(x, theme=path.strip("/"))
            return
        if read and path == "/version.json":
            self.front.version(x)
            return
        if read and path == "/random":
            self.front.random(x)
            return
        if read and (path == "/hall" or path.startswith("/hall/")):
            self.hall.get(x, path)
            return
        if read and path.startswith(pygbag.ROUTE):
            self.runtime.get(x, path[len(pygbag.ROUTE) :])
            return
        if read and path == "/robots.txt":
            self.front.robots(x)
            return
        if read and path == landing.OG_IMAGE_PATH:
            self.front.ogImage(x)
            return
        if read and path == "/api/games":
            self.reads.games(x)
            return
        if read and path == "/api/activity":
            self.reads.activity(x)
            return
        if path == "/api/walks" and x.command == "POST":
            self.walks.leave(x)
            return
        if read and path == "/api/walks/today":
            self.walks.today(x)
            return
        match = _API_GAME.match(path)
        if match and read:
            self.reads.game(x, match.group(1))
            return
        match = _API_BUNDLE.match(path)
        if match and read:
            self.reads.bundle(x, match.group(1))
            return
        match = _API_VERSION.match(path)
        if match and x.command == "PUT":
            self.uploads.upload(x, match.group(1), match.group(2))
            return
        match = _API_CURRENT.match(path)
        if match and x.command == "POST":
            self.uploads.rollback(x, match.group(1))
            return
        if read and not path.startswith("/api/"):
            x.notFound("There is no page at this address.", plain={"error": "not found"})
            return
        x.json(404, {"error": "not found"})


def makeHandler(arcade):
    """The request handler class for http.server: verbs, and nothing else."""
    routes = Routes(arcade)

    class Handler(Exchange):
        def do_GET(self):
            routes.dispatch(self, read=True)

        def do_HEAD(self):
            routes.dispatch(self, read=True)

        def do_PUT(self):
            routes.dispatch(self, read=False)

        def do_POST(self):
            routes.dispatch(self, read=False)

    Handler.arcade = arcade
    return Handler
