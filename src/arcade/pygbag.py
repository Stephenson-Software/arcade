# @author Daniel McCoy Stephenson
"""arcade's own copy of the Pygame runtime.

A game built with pygbag is a small page that loads CPython and pygame-ce from
pygame-web.github.io. arcade serves a pinned copy of those files instead, from
one address for every such game, so the games do not stop when that site does
and a browser that has played one has the runtime for the rest. A file asked for
under ROUTE that is not held is redirected to where it always was.

This module names the release and serves it; arcade.fetch_pygbag downloads it.

To move to another pygbag release, change RELEASE and look at each game: a
page is only pointed here when it asks for the release held.

Standard library only.
"""

import os
import re

UPSTREAM = "https://pygame-web.github.io/cdn/"
ROUTE = "/runtime/pygbag/"
RELEASE = "0.9.3"
INDEX = "index-0.9.3-cp312.json"
FILES = {
    "0.9.3/pythons.js": "6da43e3e62c3db933421b99681e8ef99ed9b0ce1589ed8a0c69b88443278e019",
    "0.9.3/cpythonrc.py": "b8a0b8168b58ef7c38c17d4705c9cbe1751fa667a0a6d26ed26f0537134735de",
    "0.9.3/empty.html": "b0693dc92f76e08bf1485b3dd9b514a2e31dfd6f39422a6b60edb722671dc98f",
    "0.9.3/empty.ogg": "884c20d864222b845aa78fb078ec370f4ddaa203cd92ace28440ed7733403b40",
    "0.9.3/cpython312/main.js": "01c4e4dc7145a482ad259d8272ce73d97b58ec2a141bfb57e620347730d159c7",
    "0.9.3/cpython312/main.data": "b068df4d59b06b113cfc3c4d6419bdf699d2c2eeb547c9119e2044c98cdc4a59",
    "0.9.3/cpython312/main.wasm": "3cfb882de90feeb367325f0c58731932880c8f424fb5a670b98d035ae862b280",
    "cp312/pygame_ce-2.5.7-cp312-cp312-wasm32_bi_emscripten.whl": "4f2caa3020592950565f3649c41e2eeacd001be93da892d60e5a4a43d893a323",
    # The terminal pygbag starts on a desktop browser only.
    "vtx.js": "9c5f4de60a85dad9093862715094d67d9c8065872657ad3effa1a6cac6834797",
    "vt/xterm.js": "f0aea0f75f48559013ae6643c2479dd737d26da42d5524e6d2b70915ae6523c7",
    "vt/xterm.css": "832f3f2c603b43ad4351ff04970150cc7a873014276db126a6065c6dd81e4872",
    "vt/xterm-addon-image.js": "a4795cf0998c595de120f79a69c6e522db5fff28dba7c50c1e872ea81a89fd81",
    INDEX: "ec6edacc1b95700c99b8daecb8ce3949e58e96a1da5234c81d8a0071aa537213",
}
TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".py": "text/plain; charset=utf-8",
    ".wasm": "application/wasm",
    ".ogg": "audio/ogg",
}
# A file of the runtime's site: plain names, no "..", no "//".
_NAME = re.compile(r"^(?:[A-Za-z0-9_+-][A-Za-z0-9_.+-]*/)*[A-Za-z0-9_+-][A-Za-z0-9_.+-]*$")
# The runtime's startup script, and the line of it after which arcade says where
# the package index and the packages are (PYGPI is pygbag's own setting for it;
# the page's own Python runs too late to say so).
STARTUP = RELEASE + "/cpythonrc.py"
STARTUP_LINE = b"\nimport inspect\n"


class Runtime(object):
    """The copy in `directory`, served under `origin`. Not `ready` when a file
    is missing: every page then keeps the address it was built with."""

    def __init__(self, directory, origin):
        self.directory = directory
        self.base = origin + ROUTE
        self.ready = bool(directory) and all(os.path.isfile(self.path(name)) for name in FILES)

    def path(self, name):
        return os.path.join(self.directory, *name.split("/"))

    def holds(self, name):
        return self.ready and name in FILES

    def contentType(self, name):
        return TYPES.get(os.path.splitext(name)[1], "application/octet-stream")

    def cacheControl(self, name):
        if name == STARTUP:
            return "public, max-age=3600"  # it holds this arcade's address
        if name == INDEX:
            return "no-cache"  # it keeps its name when packages are added to it
        return "public, max-age=31536000, immutable"

    def elsewhere(self, name):
        """Where a file that is not held always was; None if it is no file's name."""
        return UPSTREAM + name if self.ready and _NAME.match(name) else None

    def etag(self, name):
        return '"pygbag-%s"' % FILES[name][:16]

    def localise(self, page):
        """`page` loading the runtime from here, if it asks for this release."""
        if not self.ready:
            return page
        return page.replace((UPSTREAM + RELEASE + "/").encode("ascii"), (self.base + RELEASE + "/").encode("ascii"))

    def startup(self):
        """The startup script, looking for packages at this address."""
        with open(self.path(STARTUP), "rb") as handle:
            script = handle.read()
        setting = 'import os\n\nos.environ["PYGPI"] = "%s"\n' % self.base
        return script.replace(STARTUP_LINE, STARTUP_LINE + setting.encode("ascii"), 1)
