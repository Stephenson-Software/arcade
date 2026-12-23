# @author Daniel McCoy Stephenson
"""Production adapters for arcade.web.ports."""

from arcade.web.adapters.random_chooser import RandomChooser
from arcade.web.adapters.remote_posters import RemotePosters
from arcade.web.adapters.system_clock import SystemClock

__all__ = ["RandomChooser", "RemotePosters", "SystemClock"]
