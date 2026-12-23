# @author Daniel McCoy Stephenson
"""Milestones: which points in a game may its page report reaching?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Milestones(Protocol):
    """Each game's milestones, in the order a player meets them.

    of(slug) -> a tuple of ids, empty for a game that has none. Never raises:
                a list that cannot be read only means nothing is measured.
    """

    def of(self, slug):
        ...
