# @author Daniel McCoy Stephenson
"""The web layer: HTTP in front of the hosting core.

    server.makeServer -> routes.Routes      which area answers
                      -> games, front, hall, reads, uploads, walks, runtime
                      -> server.Arcade      the hosting core, and the ports below

exchange.Exchange reads the request and writes the response for all of them; it
alone sets the Cross-Origin headers and opens the files that are sent.

  Port            Production adapter             Test double
  Clock           adapters.SystemClock           FakeClock
  Chooser         adapters.RandomChooser         FakeChooser
  FetchedPosters  adapters.RemotePosters         FakePosters
  WalkLog         arcade.walks.Walks             FakeWalkLog
  RuntimeFiles    arcade.pygbag.Runtime          FakeRuntime

The areas never import an adapter: they reach a port through the Arcade they
are given (tests/test_web_architecture.py enforces it). To add an address: a
method on the area it belongs to, and a line in routes.Routes.
"""
