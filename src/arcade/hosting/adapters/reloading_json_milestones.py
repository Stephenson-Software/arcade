# @author Daniel McCoy Stephenson
"""ReloadingJsonMilestones: the Milestones read from milestones.json."""

import os
import threading

from arcade import milestones


class ReloadingJsonMilestones(object):
    """The file, reloaded when it changes. Without one no game has milestones;
    one that no longer parses is logged and the last good one is kept."""

    def __init__(self, path, log):
        self.path = path
        self._log = log
        self._lock = threading.Lock()
        self._mtime = None
        self._games = {}

    def of(self, slug):
        try:
            mtime = os.stat(self.path).st_mtime_ns
        except OSError:
            return self._games.get(slug, ())
        with self._lock:
            if mtime != self._mtime:
                self._mtime = mtime
                try:
                    self._games = milestones.load(self.path)
                except (milestones.MilestonesError, OSError) as e:
                    self._log("milestones invalid, keeping the last good ones: %s" % e)
            return self._games.get(slug, ())
