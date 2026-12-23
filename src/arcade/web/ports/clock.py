# @author Daniel McCoy Stephenson
"""Clock: what time is it?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    """utcNow() -> the time as an aware UTC datetime. Never raises."""

    def utcNow(self): ...
