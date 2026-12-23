# @author Daniel McCoy Stephenson
"""The arcade HTTP server (RFC 0006 §4): its state, and how to start it. The web
layer itself is arcade.web.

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

import http.server
import os
import sys

from arcade import hosting, pages, precompress, pygbag, remote, visits, walks
from arcade.config import Config
from arcade.web.adapters import RandomChooser, RemotePosters, SystemClock
from arcade.web.exchange import ISOLATION_HEADERS, byteRange
from arcade.web.routes import makeHandler

__all__ = ["Arcade", "Config", "ISOLATION_HEADERS", "Server", "byteRange", "log", "makeHandler", "makeServer"]

MAX_REAL_VISITS = 20000  # a day, about 2 MB; beyond it real plays are not counted
MAX_MARKS = 40000  # a day, about 4 MB: the lengths and milestones those plays reach


def log(message):
    print("[arcade] %s" % message, file=sys.stderr, flush=True)


class Arcade(object):
    """The state one server process shares across requests: the hosting core
    (arcade.hosting) and what the web layer (arcade.web) asks beside it."""

    def __init__(self, config, reporter=None):
        self.config = config
        self.log = log
        self.clock = SystemClock()
        self.chooser = RandomChooser()
        # The caller's choice: None when trace is off (arcade.__main__).
        self.reporter = reporter
        # Which visitors have already played each game today: keyed hashes in
        # memory only, forgotten at midnight UTC (arcade.visits).
        self.visits = visits.Visits()
        # The same rule for real plays, in its own set so they cannot use up
        # the page plays' room.
        self.realVisits = visits.Visits(maxKeys=MAX_REAL_VISITS)
        # And for what those plays go on to reach.
        self.markVisits = visits.Visits(maxKeys=MAX_MARKS)
        # arcade's copy of the Pygame runtime, if it has one.
        self.pygbag = pygbag.Runtime(config.pygbagDir, "https://%s" % config.domain)
        # Index pages with the page hook applied, and the hook's scripts.
        self.pages = pages.Pages(runtime=self.pygbag)
        self.scripts = pages.scripts()
        # Trailer stills and release notes, fetched in the background and
        # kept beside the games (a dot name, so never a slug).
        self.remote = remote.Remote(os.path.join(config.dataDirectory, ".remote"), enabled=config.remoteFetch)
        self.posters = RemotePosters(self.remote)
        # Builds the registry first (a bad games.yaml raises here), then the store.
        service = hosting.Service(
            config,
            notes=self.remote,
            visits=self.visits,
            realVisits=self.realVisits,
            markVisits=self.markVisits,
            log=log,
            reporter=reporter,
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


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def makeServer(arcade, host="0.0.0.0", port=8080):
    return Server((host, port), makeHandler(arcade))
