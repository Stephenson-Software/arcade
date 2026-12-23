# @author Daniel McCoy Stephenson
"""FetchedPosters: has arcade found a picture of this game itself?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class FetchedPosters(Protocol):
    """Pictures arcade looked up for games with none of their own.

    url(slug, urls) -> the picture's address under /hall/, or None when there
                    is none yet. `urls` is where one may be found: a lookup is
                    queued, never waited for.
    file(slug)   -> the path of the picture on disk, or None.

    Neither raises; both are thread-safe.
    """

    def url(self, slug, urls): ...

    def file(self, slug): ...
