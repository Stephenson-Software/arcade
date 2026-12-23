# @author Daniel McCoy Stephenson
"""RuntimeFiles: which files of the Pygame runtime are held here?"""

from typing import Protocol, runtime_checkable


@runtime_checkable
class RuntimeFiles(Protocol):
    """holds(name)      -> is this file held? Never, when the copy is incomplete.
    elsewhere(name)  -> the original address of one that is not, or None when
                        `name` is no file's name or there is no copy at all
    localise(page)   -> a game's page (bytes), loading the runtime from here
                        when it can be; otherwise the page as it was

    and for a file that is held: path(name), contentType(name),
    cacheControl(name), etag(name); startup() -> the startup script's bytes.
    Thread-safe.
    """

    def holds(self, name): ...

    def elsewhere(self, name): ...

    def localise(self, page): ...

    def path(self, name): ...

    def contentType(self, name): ...

    def cacheControl(self, name): ...

    def etag(self, name): ...

    def startup(self): ...
