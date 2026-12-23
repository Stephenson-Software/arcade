# @author Daniel McCoy Stephenson
"""Command line: serve, generate routers, check a registry, hash a token.

    python -m arcade serve
    python -m arcade routers --registry games.yaml [--domain play.example.com] [--check FILE]
    python -m arcade hosts --registry games.yaml [--domain ...] [--games-only]
    python -m arcade check-registry games.yaml [--domain ...]
    python -m arcade hash-token            (reads the token from stdin)
    python -m arcade real-plays [--data /data] [--days 35]
    python -m arcade check-milestones --registry games.yaml --milestones milestones.json
    python -m arcade export-plays          (every game's daily totals, as JSON)
    python -m arcade weekly-report --plays plays.json [--social social.json] --out DIRECTORY
"""

import argparse
import datetime
import json
import os
import sys

from arcade import __version__, milestones, playexport, registry, routers, weekly
from arcade.hosting import hashToken
from arcade.server import Arcade, Config, log, makeServer
from arcade.store import DAILY_DAYS, Store, utcToday

DEFAULT_DOMAIN = "play.danielstephenson.dev"
REGISTRY_HELP = "the games.yaml to read"
DOMAIN_HELP = "the arcade's own domain, play.<base> (default: %s)" % DEFAULT_DOMAIN


def _reporter():
    """A trace client for `page-served` events, or None when no key is set."""
    key = os.environ.get("ARCADE_TRACE_KEY", "").strip()
    if not key:
        return None
    from arcade.trace_client import TraceClient

    return TraceClient(
        os.environ.get("ARCADE_TRACE_URL", "https://trace.danielstephenson.dev"),
        os.environ.get("ARCADE_TRACE_PROGRAM", "arcade"),
        __version__,
        key=key,
    )


def serve(arguments):
    config = Config.fromEnvironment()
    reporter = _reporter()
    arcade = Arcade(config, reporter=reporter)
    host = os.environ.get("ARCADE_HOST", "0.0.0.0")
    port = int(os.environ.get("ARCADE_PORT", "8080"))
    server = makeServer(arcade, host, port)
    log(
        "arcade %s serving *.%s on %s:%d (data %s, registry %s, trace %s)"
        % (
            __version__,
            config.domain,
            host,
            port,
            config.dataDirectory,
            config.registryPath,
            "on" if reporter is not None and reporter.enabled else "off",
        )
    )
    if reporter is not None:
        reporter.report("startup")
    try:
        server.serve_forever()
    finally:
        if reporter is not None:
            reporter.close()
    return 0


def routersCommand(arguments):
    loaded = registry.load(arguments.registry, domain=arguments.domain)
    text = routers.render(loaded, arguments.domain)
    if arguments.check:
        try:
            with open(arguments.check, "r", encoding="utf-8") as existing:
                current = existing.read()
        except FileNotFoundError:
            current = None
        if current != text:
            print(
                "%s is stale: regenerate it with\n  python -m arcade routers --registry %s "
                "--domain %s > %s" % (arguments.check, arguments.registry, arguments.domain, arguments.check),
                file=sys.stderr,
            )
            return 1
        print("%s matches %s" % (arguments.check, arguments.registry))
        return 0
    sys.stdout.write(text)
    return 0


def hostsCommand(arguments):
    loaded = registry.load(arguments.registry, domain=arguments.domain)
    for _, host in routers.hosts(loaded, arguments.domain, includeApi=not arguments.games_only):
        print(host)
    return 0


def checkRegistry(arguments):
    loaded = registry.load(arguments.registry, domain=arguments.domain)
    print("%s: %d game(s) OK" % (arguments.registry, len(loaded)))
    return 0


def hashTokenCommand(arguments):
    token = sys.stdin.readline().strip()
    if not token:
        print("hash-token: no token on stdin", file=sys.stderr)
        return 2
    print(hashToken(token))
    return 0


def realPlaysCommand(arguments):
    """Page plays beside real plays, per UTC day and game."""
    if not os.path.isdir(arguments.data):
        print("real-plays: no data directory at %s" % arguments.data, file=sys.stderr)
        return 1
    store = Store(arguments.data)
    today = utcToday()
    oldest = (today - datetime.timedelta(days=arguments.days - 1)).isoformat()
    rows, firsts = [], []
    for slug in sorted(os.listdir(arguments.data)):
        if slug.startswith(".") or not os.path.isdir(os.path.join(arguments.data, slug)):
            continue
        loads, real = store.daily(slug), store.realDaily(slug)
        firsts += real
        rows += [(day, slug, loads.get(day, 0), real.get(day, 0)) for day in set(loads) | set(real) if day >= oldest]
    # Before the first real play anywhere there was nothing to count them with.
    began = min(firsts) if firsts else None
    print("%-10s  %-28s %6s %6s" % ("day (UTC)", "game", "loads", "real"))
    for day, slug, loads, real in sorted(rows):
        print("%-10s  %-28s %6d %6s" % (day, slug, loads, real if began and day >= began else "-"))
    return 0


def exportPlaysCommand(arguments):
    """Every game's daily totals as JSON, for the weekly report."""
    if not os.path.isdir(arguments.data):
        print("export-plays: no data directory at %s" % arguments.data, file=sys.stderr)
        return 1
    store = Store(arguments.data)
    loaded = registry.load(arguments.registry, domain=arguments.domain)
    listed = milestones.load(arguments.milestones) if os.path.exists(arguments.milestones) else {}
    now = datetime.datetime.now(datetime.timezone.utc)
    export = playexport.document(loaded, store.history, lambda slug: listed.get(slug, ()), now, arguments.days)
    print(json.dumps(export, sort_keys=True))
    return 0


def checkMilestonesCommand(arguments):
    """Validate milestones.json, and that every game in it is registered."""
    loaded = registry.load(arguments.registry, domain=arguments.domain)
    listed = milestones.load(arguments.milestones)
    unknown = sorted(slug for slug in listed if loaded.get(slug) is None)
    if unknown:
        print("%s: not in the registry: %s" % (arguments.milestones, ", ".join(unknown)), file=sys.stderr)
        return 1
    print("%s: %d game(s) OK" % (arguments.milestones, len(listed)))
    return 0


def weeklyReportCommand(arguments):
    """The two exports -> <out>/<monday>.html, and a summary on stdout."""

    def read(path):
        with open(path, "r", encoding="utf-8") as source:
            export = json.load(source)
        if export.get("format") != 1:
            raise ValueError("%s is not an export this version reads" % path)
        return export

    monday = weekly.weekOf(arguments.week) if arguments.week else weekly.lastWeek(utcToday())
    try:
        plays, social = read(arguments.plays), read(arguments.social) if arguments.social else None
    except ValueError as e:
        print("weekly-report: %s" % e, file=sys.stderr)
        return 1
    report = weekly.compile(plays, social, monday)
    os.makedirs(arguments.out, exist_ok=True)
    path = os.path.join(arguments.out, "%s.html" % monday)
    with open(path, "w", encoding="utf-8") as out:
        out.write(weekly.page(report))
    sys.stdout.write(weekly.text(report))
    print(path)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="arcade", description=__doc__.splitlines()[0])
    parser.add_argument("--version", action="version", version="arcade " + __version__)
    commands = parser.add_subparsers(dest="command")
    commands.required = True

    commands.add_parser("serve", help="run the server (configured by ARCADE_* variables)")

    for name, helpText in (
        ("routers", "print the Traefik routers for games.yaml"),
        ("hosts", "print every host arcade answers, one per line"),
    ):
        command = commands.add_parser(name, help=helpText)
        command.add_argument("--registry", required=True, help=REGISTRY_HELP)
        command.add_argument("--domain", default=DEFAULT_DOMAIN, help=DOMAIN_HELP)
        if name == "routers":
            command.add_argument("--check", metavar="FILE", help="exit 1 if FILE differs from the output")
        else:
            command.add_argument("--games-only", action="store_true", help="leave out play.<base> itself")

    check = commands.add_parser("check-registry", help="validate games.yaml")
    check.add_argument("registry", help=REGISTRY_HELP)
    check.add_argument("--domain", default=DEFAULT_DOMAIN, help=DOMAIN_HELP)

    commands.add_parser("hash-token", help="print the sha256 of a token read from stdin")

    compare = commands.add_parser("real-plays", help="page loads beside real plays, per game per UTC day")
    compare.add_argument("--data", default=os.environ.get("ARCADE_DATA", "/data"), help="the data directory")
    compare.add_argument("--days", type=int, default=DAILY_DAYS, help="how many days back (default: %(default)s)")

    export = commands.add_parser("export-plays", help="every game's daily totals as JSON")
    export.add_argument("--data", default=os.environ.get("ARCADE_DATA", "/data"), help="the data directory")
    export.add_argument(
        "--days", type=int, default=playexport.DAYS, help="how many days, today included (default: %(default)s)"
    )
    checkMilestones = commands.add_parser("check-milestones", help="validate milestones.json")
    for command in (export, checkMilestones):
        command.add_argument(
            "--registry", default=os.environ.get("ARCADE_REGISTRY", "/config/games.yaml"), help=REGISTRY_HELP
        )
        command.add_argument("--domain", default=DEFAULT_DOMAIN, help=DOMAIN_HELP)
        command.add_argument(
            "--milestones", default=os.environ.get("ARCADE_MILESTONES", "/config/milestones.json")
        )

    report = commands.add_parser("weekly-report", help="compare each game's week with the one before")
    report.add_argument("--plays", required=True, metavar="FILE", help="what export-plays printed")
    report.add_argument("--social", metavar="FILE", help="what arcade-social's export-activity printed")
    report.add_argument(
        "--week", type=datetime.date.fromisoformat, metavar="DAY", help="any day of it (default: last week)"
    )
    report.add_argument("--out", required=True, metavar="DIRECTORY")

    arguments = parser.parse_args(argv)
    handlers = {
        "serve": serve,
        "routers": routersCommand,
        "hosts": hostsCommand,
        "check-registry": checkRegistry,
        "hash-token": hashTokenCommand,
        "real-plays": realPlaysCommand,
        "export-plays": exportPlaysCommand,
        "check-milestones": checkMilestonesCommand,
        "weekly-report": weeklyReportCommand,
    }
    try:
        return handlers[arguments.command](arguments)
    except (registry.RegistryError, milestones.MilestonesError, OSError) as e:
        print("arcade: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
