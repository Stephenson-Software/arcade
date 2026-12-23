# @author Daniel McCoy Stephenson
"""Versioned bundles on disk (RFC 0006 §4).

    <root>/<slug>/<version>/index.html
    <root>/<slug>/<version>/game.zip
    <root>/<slug>/<version>/version.txt
    <root>/<slug>/<version>/.uploaded     (time.time_ns() at upload, for pruning)
    <root>/<slug>/current                 (the live version's name)
    <root>/<slug>/.added                  (time.time_ns() of the slug's first upload)
    <root>/<slug>/plays                   (all-time play count)
    <root>/<slug>/.plays-daily            (plays per UTC day, the last DAILY_DAYS days; RFC 0030 §2.1)
    <root>/<slug>/.real-plays-daily       (real plays per UTC day, likewise; never served)
    <root>/<slug>/.play-history-<year>.json  (daily totals kept for good; arcade.history)

A version is written into a temporary directory and renamed into place, and
`current` is replaced atomically, so a crash mid-upload leaves the previous
version live. The last KEEP versions are kept; the current one never goes.
"""

import datetime
import json
import os
import re
import shutil
import tempfile
import threading
import time

from arcade import history, precompress

VERSION_PATTERN = re.compile(r"^(?!(?:current|plays)$)[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")
# "current" (the pointer) and "plays" (the counter) are files beside the
# versions, so neither can be a version: a directory by that name would break
# the slug for good.
BUNDLE_FILES = ("index.html", "game.zip", "version.txt")
DEFAULT_KEEP = 5
_UPLOADED = ".uploaded"
_CURRENT = "current"
_PLAYS = "plays"
_ADDED = ".added"  # a dotfile: never a version name (VERSION_PATTERN)
_DAILY = ".plays-daily"  # a dotfile too, so no version name is newly refused
_REAL_DAILY = ".real-plays-daily"  # apart from the plays: measured only
DAILY_DAYS = 35  # how many UTC days of per-day counts are kept (RFC 0030 §2.1)


def utcToday():
    return datetime.datetime.now(datetime.timezone.utc).date()


class VersionExists(Exception):
    pass


class NoSuchVersion(Exception):
    pass


class Store(object):
    def __init__(self, root, keep=DEFAULT_KEEP):
        if keep < 1:
            raise ValueError("keep must be at least 1")
        self.root = root
        self.keep = keep
        self._lock = threading.Lock()
        os.makedirs(root, exist_ok=True)

    def _slugDirectory(self, slug):
        return os.path.join(self.root, slug)

    def versionDirectory(self, slug, version):
        if not VERSION_PATTERN.match(version):
            raise NoSuchVersion(version)
        return os.path.join(self._slugDirectory(slug), version)

    def versions(self, slug):
        """The slug's versions, oldest upload first."""
        directory = self._slugDirectory(slug)
        try:
            names = os.listdir(directory)
        except FileNotFoundError:
            return []
        found = []
        for name in names:
            if not VERSION_PATTERN.match(name) or name == _CURRENT:
                continue
            stamp = os.path.join(directory, name, _UPLOADED)
            try:
                with open(stamp, "r") as stampFile:
                    found.append((int(stampFile.read().strip()), name))
            except (OSError, ValueError):
                continue  # not a complete version directory
        return [name for _, name in sorted(found)]

    def current(self, slug):
        try:
            with open(os.path.join(self._slugDirectory(slug), _CURRENT), "r") as currentFile:
                version = currentFile.read().strip()
        except OSError:
            # Missing, or unreadable for any reason: nothing is live. One
            # game's broken pointer must never take down the whole API.
            return None
        if not VERSION_PATTERN.match(version):
            return None
        if not version or not os.path.isdir(self.versionDirectory(slug, version)):
            return None
        return version

    def filePath(self, slug, version, name):
        if name not in BUNDLE_FILES:
            raise KeyError(name)
        return os.path.join(self.versionDirectory(slug, version), name)

    def sitePath(self, slug, version, relative):
        """The on-disk path of a static bundle's file, or None if the
        relative path is unacceptable or the file is not there."""
        from arcade.bundle import BundleError, checkSitePath

        try:
            relative = checkSitePath(relative)
        except BundleError:
            return None
        if relative == _UPLOADED:
            return None
        root = self.versionDirectory(slug, version)
        path = os.path.join(root, *relative.split("/"))
        # Belt and braces: the joined path must still be inside the version.
        if os.path.commonpath([os.path.realpath(root), os.path.realpath(path)]) != os.path.realpath(root):
            return None
        return path if os.path.isfile(path) else None

    def add(self, slug, version, files, activate=True, static=False):
        """Store a validated bundle. For a tak bundle, files maps each
        BUNDLE_FILES name to bytes; for a static one (static=True), every
        relative path to bytes, index.html and version.txt included."""
        if not VERSION_PATTERN.match(version):
            raise ValueError("bad version %r" % version)
        if static:
            from arcade.bundle import checkSitePath

            for name in files:
                checkSitePath(name)
            if "index.html" not in files or "version.txt" not in files:
                raise ValueError("a static bundle needs index.html and version.txt")
            if _UPLOADED in files:
                raise ValueError("%s is reserved" % _UPLOADED)
        elif sorted(files) != sorted(BUNDLE_FILES):
            raise ValueError("a bundle is exactly %s" % ", ".join(BUNDLE_FILES))
        slugDirectory = self._slugDirectory(slug)
        final = os.path.join(slugDirectory, version)
        if os.path.exists(final):
            raise VersionExists(version)
        os.makedirs(slugDirectory, exist_ok=True)
        # Written and compressed outside the lock: gzipping a multi-MB .wasm
        # at level 9 takes seconds, and the lock also guards play counting.
        staging = tempfile.mkdtemp(prefix=".upload-", dir=slugDirectory)
        try:
            for name, data in files.items():
                target = os.path.join(staging, *name.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as out:
                    out.write(data)
            # Each compressible file's .gz sibling, once, so serving it never
            # compresses anything (arcade.precompress).
            precompress.precompressTree(staging)
            uploaded = time.time_ns()
            with open(os.path.join(staging, _UPLOADED), "w") as stamp:
                stamp.write(str(uploaded))
            with self._lock:
                if os.path.exists(final):
                    raise VersionExists(version)
                self._recordAdded(slug, uploaded)
                os.rename(staging, final)
                if activate:
                    self._writeCurrent(slug, version)
                self._prune(slug)
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise

    def added(self, slug):
        """When the slug's first version was uploaded (time.time_ns()), or
        None when that is not known. Recorded in .added at the first upload;
        for a slug uploaded before arcade kept that record, its oldest
        version's upload time, but only while no version has ever been
        pruned (fewer than `keep`), since after that the first is gone."""
        try:
            with open(os.path.join(self._slugDirectory(slug), _ADDED), "r") as stamp:
                return int(stamp.read().strip())
        except (OSError, ValueError):
            pass
        return self._oldestUpload(slug)

    def _oldestUpload(self, slug):
        versions = self.versions(slug)
        if not versions or len(versions) >= self.keep:
            return None
        try:
            with open(os.path.join(self._slugDirectory(slug), versions[0], _UPLOADED), "r") as stamp:
                return int(stamp.read().strip())
        except (OSError, ValueError):
            return None

    def _recordAdded(self, slug, now):
        """Under the lock, before a new version lands: write .added if it is
        missing and the first upload is known (this one, or an old one)."""
        path = os.path.join(self._slugDirectory(slug), _ADDED)
        if os.path.exists(path):
            return
        first = now if not self.versions(slug) else self._oldestUpload(slug)
        if first is None:
            return  # pruned before arcade kept the record: the registry's added: says
        handle, temporary = tempfile.mkstemp(prefix=".added-", dir=self._slugDirectory(slug))
        try:
            with os.fdopen(handle, "w") as out:
                out.write("%d\n" % first)
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def plays(self, slug):
        """How many times the game's page has been served to a person."""
        try:
            with open(os.path.join(self._slugDirectory(slug), _PLAYS), "r") as counter:
                return max(0, int(counter.read().strip()))
        except (OSError, ValueError):
            return 0

    def daily(self, slug):
        """The game's plays per UTC day, {"YYYY-MM-DD": n}, for at most the
        last DAILY_DAYS days. Dates and counts only: nothing about who
        played. A file that cannot be read reads as empty."""
        return self._readDaily(slug, _DAILY)

    def realDaily(self, slug):
        """The same for real plays: the days someone used the page."""
        return self._readDaily(slug, _REAL_DAILY)

    def _readDaily(self, slug, name):
        try:
            with open(os.path.join(self._slugDirectory(slug), name), "r") as counts:
                raw = json.load(counts)
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        out = {}
        for day, n in raw.items():
            try:
                datetime.date.fromisoformat(day)
            except (TypeError, ValueError):
                continue
            if isinstance(n, int) and not isinstance(n, bool) and n > 0:
                out[day] = n
        return out

    def recentPlays(self, slug, days, today=None):
        """Plays over the `days` complete UTC days before `today` (default:
        the current UTC date). Today itself is never counted, so the total
        changes only at midnight UTC, never at the moment of a play."""
        today = today or utcToday()
        counts = self.daily(slug)
        back = (today - datetime.timedelta(days=k) for k in range(1, days + 1))
        return sum(counts.get(day.isoformat(), 0) for day in back)

    def addPlay(self, slug, today=None):
        """Count one play: the all-time counter and today's (UTC) count, in
        one critical section. Each file is written atomically, so a crash
        never leaves a half-written one; a counter that cannot be read
        restarts at 0. Days older than DAILY_DAYS are dropped on each write."""
        today = today or utcToday()
        with self._lock:
            slugDirectory = self._slugDirectory(slug)
            os.makedirs(slugDirectory, exist_ok=True)
            count = self.plays(slug) + 1
            self._writeAtomically(slugDirectory, _PLAYS, ".plays-", "%d\n" % count)
            self._addDaily(slug, _DAILY, today, "loads")

    def addRealPlay(self, slug, today=None):
        """Count one real play in today's (UTC) count."""
        today = today or utcToday()
        with self._lock:
            os.makedirs(self._slugDirectory(slug), exist_ok=True)
            self._addDaily(slug, _REAL_DAILY, today, "real")

    def addDetails(self, slug, marks, today=None):
        """Count one more of each (breakdown, name) today (arcade.history)."""
        today = today or utcToday()
        with self._lock:
            directory = self._slugDirectory(slug)
            os.makedirs(directory, exist_ok=True)
            history.mark(directory, today.isoformat(), marks, self._writeAtomically)

    def history(self, slug):
        """Every day's totals, {"YYYY-MM-DD": totals} (arcade.history), with
        the days that so far are only in the working counts."""
        days = history.read(self._slugDirectory(slug))
        for measure, counts in (("loads", self.daily(slug)), ("real", self.realDaily(slug))):
            for day, n in counts.items():
                totals = days.setdefault(day, {})
                totals[measure] = max(n, totals.get(measure, 0))
        return days

    def _addDaily(self, slug, name, today, measure):
        """Under the lock: one more on `today` in a per-day file, and in the
        history as `measure` before the old days are dropped from the file."""
        counts = self._readDaily(slug, name)
        key = today.isoformat()
        counts[key] = counts.get(key, 0) + 1
        remembered = counts
        oldest = (today - datetime.timedelta(days=DAILY_DAYS - 1)).isoformat()
        # ISO dates sort as strings.
        counts = {day: n for day, n in sorted(counts.items()) if day >= oldest}
        text = json.dumps(counts, sort_keys=True) + "\n"
        self._writeAtomically(self._slugDirectory(slug), name, ".daily-", text)
        history.remember(self._slugDirectory(slug), measure, remembered, self._writeAtomically)

    @staticmethod
    def _writeAtomically(directory, name, prefix, text):
        handle, temporary = tempfile.mkstemp(prefix=prefix, dir=directory)
        try:
            with os.fdopen(handle, "w") as out:
                out.write(text)
            os.replace(temporary, os.path.join(directory, name))
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def setCurrent(self, slug, version):
        with self._lock:
            if version not in self.versions(slug):
                raise NoSuchVersion(version)
            self._writeCurrent(slug, version)

    def _writeCurrent(self, slug, version):
        slugDirectory = self._slugDirectory(slug)
        handle, temporary = tempfile.mkstemp(prefix=".current-", dir=slugDirectory)
        try:
            with os.fdopen(handle, "w") as out:
                out.write(version + "\n")
            os.replace(temporary, os.path.join(slugDirectory, _CURRENT))
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def _prune(self, slug):
        versions = self.versions(slug)
        live = self.current(slug)
        excess = len(versions) - self.keep
        for version in versions:
            if excess <= 0:
                break
            if version == live:
                continue
            shutil.rmtree(os.path.join(self._slugDirectory(slug), version), ignore_errors=True)
            excess -= 1
