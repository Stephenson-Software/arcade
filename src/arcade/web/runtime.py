# @author Daniel McCoy Stephenson
"""arcade's own copy of the Pygame runtime (arcade.pygbag), over HTTP."""

from arcade import pygbag


class RuntimeSite(object):
    """The names under pygbag.ROUTE."""

    def __init__(self, arcade):
        self.arcade = arcade

    def get(self, x, name):
        """One file of the Pygame runtime, for any game's page. A file or
        package arcade does not hold is still where it always was."""
        runtime = self.arcade.pygbag
        anyone = ("Access-Control-Allow-Origin", "*")
        if not runtime.holds(name):
            elsewhere = runtime.elsewhere(name)
            if elsewhere is None:
                x.text(404, "Not found")
            else:
                x.send(302, headers=(anyone, ("Location", elsewhere)))
            return
        contentType, cache = runtime.contentType(name), runtime.cacheControl(name)
        if name == pygbag.STARTUP:
            x.send(200, runtime.startup(), contentType, (anyone, ("Cache-Control", cache)))
            return
        x.stream(
            runtime.path(name),
            contentType,
            runtime.etag(name),
            extra=(anyone,),
            backfill=False,
            ranges=True,
            cache=cache,
        )
