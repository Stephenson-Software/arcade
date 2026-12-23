# @author Daniel McCoy Stephenson
"""The trailer stills arcade.remote looked up and keeps on disk."""

import os


class RemotePosters(object):
    def __init__(self, remote):
        self.remote = remote

    def url(self, slug, urls):
        path = self.remote.poster(slug, urls)
        if path is None:
            return None
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            return None
        return "fetched/%s.jpg?v=%x" % (slug, stamp)

    def file(self, slug):
        path = os.path.join(self.remote.root, "posters", slug + ".jpg")
        return path if os.path.isfile(path) else None
