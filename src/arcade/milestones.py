# @author Daniel McCoy Stephenson
"""milestones.json: the points in each game its page may report reaching.

    {"ophidian": ["level-2", "level-5"], "fishe": ["first-catch", "retired"]}

Ids in the order a player meets them, which is the order the weekly report
shows them in. Only a listed id is counted (arcade.hosting.details), so a page
cannot invent one. An achievement's id serves as a milestone as it is: the
arcade clients announce every unlock, signed in or not.
"""

import json
import re

from arcade.registry import SLUG_PATTERN

ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
MAX_MILESTONES = 20


class MilestonesError(ValueError):
    pass


def _onceEach(pairs):
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise MilestonesError("a game is listed twice")
    return dict(pairs)


def parse(text):
    """{slug: (id, ...)}; MilestonesError says what is wrong and where."""
    try:
        raw = json.loads(text, object_pairs_hook=_onceEach)
    except MilestonesError:
        raise
    except ValueError as e:
        raise MilestonesError("not JSON: %s" % e)
    if not isinstance(raw, dict):
        raise MilestonesError("expected an object of slug: [ids]")
    for slug, ids in raw.items():
        if not SLUG_PATTERN.match(slug):
            raise MilestonesError("bad slug %r" % slug)
        if not isinstance(ids, list) or not all(isinstance(i, str) and ID_PATTERN.match(i) for i in ids):
            raise MilestonesError("%s: every id must match %s" % (slug, ID_PATTERN.pattern))
        if len(set(ids)) != len(ids):
            raise MilestonesError("%s: an id is listed twice" % slug)
        if len(ids) > MAX_MILESTONES:
            raise MilestonesError("%s: at most %d milestones" % (slug, MAX_MILESTONES))
    return {slug: tuple(ids) for slug, ids in raw.items()}


def load(path):
    with open(path, "r", encoding="utf-8") as source:
        return parse(source.read())
