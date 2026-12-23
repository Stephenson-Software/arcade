# @author Daniel McCoy Stephenson
"""In-memory stand-ins for arcade.web.ports; tests/test_web_contracts.py holds
them to the same rules as the production adapters."""

import datetime

from arcade import walks


class FakeClock(object):
    def __init__(self, now=datetime.datetime(2026, 12, 22, 23, 50, tzinfo=datetime.timezone.utc)):
        self.now = now

    def utcNow(self):
        return self.now


class FakeChooser(object):
    """The last one, and what it was asked."""

    def __init__(self):
        self.pools = []

    def choose(self, pool):
        self.pools.append(list(pool))
        return pool[-1]


class FakePosters(object):
    def __init__(self, files=None):
        self.files = files or {}

    def url(self, slug, urls):
        return "fetched/%s.jpg?v=1" % slug if slug in self.files else None

    def file(self, slug):
        return self.files.get(slug)


class FakeWalkLog(object):
    def __init__(self, full=False):
        self.kept = []
        self.full = full

    def add(self, walk):
        if self.full:
            raise OSError("no space left")
        self.kept.append(walk)

    def sample(self):
        return list(self.kept) if len(self.kept) >= walks.K else []


class FakeRuntime(object):
    def __init__(self, files=None):
        self.files = files or {}

    def holds(self, name):
        return name in self.files

    def elsewhere(self, name):
        return "https://elsewhere.example/" + name if self.files and ".." not in name else None

    def localise(self, page):
        return page.replace(b"pygame-web.github.io", b"here") if self.files else page

    def path(self, name):
        return self.files[name]

    def contentType(self, name):
        return "text/plain"

    def cacheControl(self, name):
        return "no-cache"

    def etag(self, name):
        return '"%s"' % name.replace("/", "-")

    def startup(self):
        return b"import inspect\n"
