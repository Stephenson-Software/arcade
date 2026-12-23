# @author Daniel McCoy Stephenson
"""PlayCounter: how many times has a game been played?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class PlayCounter(Protocol):
    """A game's play count.

    plays(slug)   -> the total count, 0 for a game never played
    addPlay(slug) counts one play today. OSError if it cannot be recorded;
                  the caller logs that and carries on (a lost play is not an
                  error the player should see).
    addRealPlay(slug) counts one real play today (someone used the page),
                  apart from the plays above; OSError likewise.
    realDaily(slug) -> {"YYYY-MM-DD": n} real plays per UTC day.

    addDetails(slug, marks) counts one more of each (breakdown, name) in
                  `marks` today (arcade.hosting.details); OSError likewise.

    All may touch disk and block; all must be thread-safe.
    """

    def plays(self, slug):
        ...

    def addPlay(self, slug):
        ...

    def addRealPlay(self, slug):
        ...

    def realDaily(self, slug):
        ...

    def addDetails(self, slug, marks):
        ...
