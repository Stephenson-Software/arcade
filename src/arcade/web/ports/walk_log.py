# @author Daniel McCoy Stephenson
"""WalkLog: which walks were left in the hall?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class WalkLog(Protocol):
    """add(walk) keeps one cleaned walk today; OSError if it cannot be kept.
    sample() -> a few of today's walks, [] when too few were left to show
    any without pointing at one visitor. Thread-safe."""

    def add(self, walk): ...

    def sample(self): ...
