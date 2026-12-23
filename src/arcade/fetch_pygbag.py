# @author Daniel McCoy Stephenson
"""Download arcade's copy of the Pygame runtime (arcade.pygbag).

  python -m arcade.fetch_pygbag <directory>

The Docker build runs this; the server never does. A file whose SHA-256 is not
the one the release names is refused. Standard library only.
"""

import gzip
import hashlib
import os
import sys
import urllib.request

from arcade.pygbag import FILES, INDEX, STARTUP, STARTUP_LINE, UPSTREAM

# Served without a .gz: already compressed, asked for by byte range, tiny, or
# (the startup script) changed on the way out.
_PLAIN = (".whl", ".ogg", ".html")
_NO_GZIP = (INDEX, STARTUP)


def download(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def check(name, data):
    digest = hashlib.sha256(data).hexdigest()
    if digest != FILES[name]:
        raise ValueError("%s has SHA-256 %s, not %s" % (name, digest, FILES[name]))
    if name == STARTUP and data.count(STARTUP_LINE) != 1:
        # Without it packages would quietly come from the original site.
        raise ValueError("%s has no single line to put arcade's address after" % name)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def fetch(directory, get=download):
    """Write every file of the release, checked, and its .gz to `directory`."""
    for name in FILES:
        data = get(UPSTREAM + name)
        check(name, data)
        path = os.path.join(directory, *name.split("/"))
        write(path, data)
        if not name.endswith(_PLAIN) and name not in _NO_GZIP:
            write(path + ".gz", gzip.compress(data, 9, mtime=0))


if __name__ == "__main__":
    fetch(sys.argv[1])
