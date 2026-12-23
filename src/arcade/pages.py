# @author Daniel McCoy Stephenson
"""Game index pages with the page hook applied (arcade.hosting.page_hook),
and arcade's own page scripts.

An index page is the one stored file arcade reads whole: it is changed on the
way out, so its stored .br/.gz siblings no longer match and it is compressed
here instead (gzip: the standard library has no brotli). The result is cached
by the file's path, time and size.

Standard library only.
"""

import gzip
import hashlib
import os
import threading

from arcade import hall
from arcade.hosting import page_hook

# Small on purpose: arcade runs in a 64 MB container. All 55 games' index pages
# together were 1.4 MB, compressed copies included, on 2026-12-22.
MAX_PAGE_BYTES = 1024 * 1024  # a larger index page is served as stored
MAX_CACHE_BYTES = 4 * 1024 * 1024
SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "page")


def scripts():
    """{route path: (bytes, ETag)} for every module of the page hook."""
    found = {}
    for name in page_hook.MODULES:
        with open(os.path.join(SCRIPTS, name + ".js"), "rb") as handle:
            data = handle.read()
        etag = '"arcade-%s-%s"' % (name, hashlib.sha256(data).hexdigest()[:16])
        found["%s%s.js" % (page_hook.ROUTE, name)] = (data, etag)
    return found


class Page(object):
    """One hooked page: its bytes, their gzip, and a digest for the ETag."""

    def __init__(self, body):
        self.body = body
        self.gzipped = gzip.compress(body, 6)
        self.digest = hashlib.sha256(body).hexdigest()[:12]


class Pages(object):
    def __init__(self, maxPageBytes=MAX_PAGE_BYTES, maxCacheBytes=MAX_CACHE_BYTES, runtime=None):
        self.maxPageBytes = maxPageBytes
        self.maxCacheBytes = maxCacheBytes
        self.runtime = runtime  # arcade.pygbag.Runtime, or None to leave addresses alone
        self._lock = threading.Lock()
        self._cache = {}
        self._size = 0

    def hooked(self, game, path):
        """The stored page at `path` with the hook applied, or None when it
        must be served as stored (missing, too large, or not injectable)."""
        try:
            stamp = os.stat(path)
            if stamp.st_size > self.maxPageBytes:
                return None
            blurb = hall.blurbs().get(game.slug)
            key = (game.slug, game.title, blurb, path, stamp.st_mtime_ns, stamp.st_size)
            with self._lock:
                if key in self._cache:
                    return self._cache[key]
            with open(path, "rb") as handle:
                stored = handle.read(self.maxPageBytes + 1)
        except OSError:
            return None
        if len(stored) > self.maxPageBytes:
            return None
        body = page_hook.inject(game, stored, blurb)
        if self.runtime is not None and body is not stored:
            body = self.runtime.localise(body)
        page = None if body is stored else Page(body)
        cost = 0 if page is None else len(page.body) + len(page.gzipped)
        with self._lock:
            if self._size + cost > self.maxCacheBytes or len(self._cache) >= 512:
                self._cache, self._size = {}, 0
            if key not in self._cache:
                self._cache[key] = page
                self._size += cost
        return page
