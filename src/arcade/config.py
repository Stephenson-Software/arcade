# @author Daniel McCoy Stephenson
"""The server's settings, normally read from ARCADE_* environment variables."""

import os

from arcade import hall

LANDING_MODES = ("page", "redirect")
DEFAULT_MAX_UPLOAD_BYTES = 64 * 1024 * 1024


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
        milestonesPath="",
    ):
        self.domain = domain.lower().strip(".")
        self.dataDirectory = dataDirectory
        self.registryPath = registryPath
        # The portal: where `/` redirects in "redirect" mode, and what the
        # landing page's "Browse all games" links to in "page" mode.
        self.landingUrl = landingUrl
        landingMode = (landingMode or "page").strip().lower()
        if landingMode not in LANDING_MODES:
            raise ValueError(
                "ARCADE_LANDING_MODE must be one of %s, not %r" % ("/".join(LANDING_MODES), landingMode)
            )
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
        # Each game's milestones (arcade.milestones); a missing file: none.
        self.milestonesPath = milestonesPath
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
            milestonesPath=environ.get("ARCADE_MILESTONES", "/config/milestones.json"),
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
