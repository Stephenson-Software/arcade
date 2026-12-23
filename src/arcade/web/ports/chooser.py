# @author Daniel McCoy Stephenson
"""Chooser: which one, at random?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Chooser(Protocol):
    """choose(pool) -> one member of a non-empty sequence. Thread-safe."""

    def choose(self, pool): ...
