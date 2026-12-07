# @author Daniel McCoy Stephenson
"""The arcade hall: one cabinet per game, as in the README picture.

This module is the one source of the hall's layout. tools/make_hall_media.py
(the README still and GIF, drawn with Strata's Python binding) and the
walkable hall at https://play.<base>/hall (drawn with Strata's web kit) both
read it, so the picture and the walk always show the same hall:

  - a roughly square arcade floor: islands of back-to-back cabinets either
    side of a centre walkway, a change and prize counter by the door;
  - the featured games (the registry's `featured:`, in its order) stand side
    by side on a raised, lit stage at the back wall, in sight from the door;
  - the rest are ordered by plays, most first, in the island nearest the door;
  - side panels are coloured by the GitHub organisation the game lives in;
  - each screen is the game's poster (https://danielstephenson.dev/trailers/
    <name>.jpg), or a picture from its README (SCREEN_OVERRIDES), or a title
    card.

Coordinates are metres. The door is at +z and the room runs towards -z. A
cabinet stands at (x, y, z) (y is above the floor only on the stage) and its
front faces (sin a, 0, cos a).

Standard library only: the server imports it.
"""

import datetime
import hashlib
import html
import json
import math
import os
import re
from urllib.parse import quote

from arcade import filters, seasons

from arcade import hall_model

POSTER = "https://danielstephenson.dev/trailers/{}.jpg"
# The trailer clip beside each poster: the screen plays it when a visitor is near.
CLIP = "https://danielstephenson.dev/trailers/{}.mp4"
RAW = "https://raw.githubusercontent.com/{repo}/HEAD/{path}"
# Games with no trailer poster yet: a picture from the game's own README.
SCREEN_OVERRIDES = {
    "belfry-bats": "docs/images/belfry-bats.png",
    "casework": "docs/media/fp-lobby-desktop.png",
    "cauldron": "docs/images/frog.png",
    "forward-two": "docs/media/river.png",
    "frozen-star": "docs/media/rooms/bridge.png",
    "ghost-lights": "docs/images/ghost-lights.png",
    "glomus": "docs/media/day.jpg",
    "haunted-hayride": "docs/media/hayride.png",
    "inkling": "assets/poster.jpg",
    "old-town-walk": "docs/images/old-town.png",
    "pumpkin": "docs/media/lit.png",
    "second-helping": "docs/preview/gate.png",
    "tapeworks": "assets/poster.jpg",
    "tugline": "docs/run.jpg",
    "viron-strata": "docs/media/web-public.png",
}

ORG_COLOURS = {
    "Preponderous-Software": (0.48, 0.32, 0.95),
    "Stephenson-Software": (0.07, 0.66, 0.74),
    "dmccoystephenson": (0.98, 0.62, 0.05),
}
OTHER_COLOUR = (0.7, 0.7, 0.7)
BODY = (0.075, 0.075, 0.10)
TRIM = (0.035, 0.035, 0.05)
BEZEL = (0.01, 0.01, 0.015)

SCREEN_TEX = (512, 288)
MARQUEE_TEX = (512, 112)

# The floor: a roughly square room, laid out like a real arcade. The door is
# in the middle of the near wall (+z), with a change and prize counter beside
# it. Short "islands" of cabinets stand back to back across the room, split
# by a wide centre walkway that runs from the door to a raised stage at the
# back wall, where the featured games stand side by side. Walkways (across the room
# between islands, down the middle and along the sides) are at least 2.5 m.
ROW_PITCH = 1.16  # metres between cabinet centres along a row
BACK_GAP = 0.04  # between the backs of two back-to-back cabinets
CENTRE_WALK = 3.2  # the walkway from the door to the stage
SIDE_WALK = 2.6  # between the outer cabinets and the side walls
AISLE = 2.8  # between one island's back row and the next island's front row
ENTRY = 5.0  # from the door wall to the first island's front
STAGE_GAP = 2.8  # from the last island's back row to the stage
STAGE_HEIGHT = 0.45
STAGE_HALF_WIDTH = 3.0  # the least: it widens for more than three featured games
STAGE_PITCH = 1.4  # metres between featured cabinets' centres on the stage
STAGE_MARGIN = 0.8  # from the outer featured cabinet's centre to the stage's end
STAGE_FAN = 0.06  # radians per metre off centre: the outer featured cabinets turn in a little
STAGE_DEPTH = 2.9
HALL_HEIGHT = 4.2
DOOR_HALF_WIDTH = 0.9
DOOR_HEIGHT = 2.5
MAX_PER_HALF_ROW = 6

# How it is lit: warm and bright, with lit panels in the ceiling.
STYLE = {
    "ambient": 0.58,
    "clear": [0.10, 0.08, 0.10],
    "wall": [0.42, 0.30, 0.34],
    "wainscot": [0.24, 0.16, 0.22],
    "ceiling": [0.20, 0.17, 0.19],
    "ceilingGrid": [0.30, 0.27, 0.28],  # the suspended ceiling's T-bars
    "neon": [1.0, 0.36, 0.72],  # the ARCADE sign's border tube
    "carpet": [0.24, 0.25, 0.50],  # mid blue, with neon shapes (carpet_pattern)
    "carpetDots": [[0.98, 0.42, 0.66], [0.99, 0.84, 0.30], [0.36, 0.86, 0.92], [0.62, 0.48, 1.0]],
    "panel": [1.0, 0.94, 0.80],
    "light": [1.0, 0.82, 0.60],
}

# A cabinet in its own frame (x to its right, y up, z out of its screen):
# its mesh is arcade.hall_model's (side panels, coin door, control deck, ...).
SIDE_SHADE = 0.85  # side art is the org colour times this
# The footprint a visitor collides with, in the cabinet's frame: x0, z0, x1, z1.
FOOTPRINT = (-0.54, -0.47, 0.54, 0.72)
SCREEN = (-0.42, 1.20, 0.42, 1.68, 0.305)  # x0, y0, x1, y1, z
MARQ = (-0.47, 2.03, 0.47, 2.23, 0.405)

# Pictures that lose the middle of a caption to the screen's 16:9: the part of
# the picture to use instead, as (left, top, right, bottom) fractions of it.
# Coastline's is the table alone, below both of its captions.
SCREEN_CROPS = {
    "coastline": (45 / 640, 90 / 400, 596 / 640, 1.0),
}


def poster_name(repo):
    """danielstephenson.dev names a trailer after the repository, in kebab case."""
    name = repo.split("/")[1]
    return re.sub(r"(?<=[a-z])([A-Z])", r"-\1", name).lower()


def poster_urls(game):
    """Where a game's screen image may be, best first."""
    urls = [POSTER.format(poster_name(game["repo"])), POSTER.format(game["slug"])]
    if game["slug"] in SCREEN_OVERRIDES:
        urls.append(RAW.format(repo=game["repo"], path=SCREEN_OVERRIDES[game["slug"]]))
    return urls


def clip_urls(game):
    """Where a game's trailer clip may be, best first (named like its poster)."""
    return [CLIP.format(poster_name(game["repo"])), CLIP.format(game["slug"])]


def org_colour(repo):
    return ORG_COLOURS.get(repo.split("/")[0], OTHER_COLOUR)


def is_featured(game):
    """Whether a /api/games entry is featured: its `featured` is its place (1 first)."""
    rank = game.get("featured")
    return isinstance(rank, int) and not isinstance(rank, bool) and rank > 0


def order(games):
    """The featured games first (on the stage), in their registry order, then
    the rest by plays, most first."""
    featured = sorted((g for g in games if is_featured(g)), key=lambda g: (g["featured"], g["slug"]))
    rest = sorted(
        (g for g in games if not is_featured(g)), key=lambda g: (-(g.get("plays") or 0), g["slug"])
    )
    return featured + rest


def centre_walk(featured):
    """The centre walkway's width: CENTRE_WALK, or wider when the featured
    cabinets spread wider than it, so that every one of them is in sight
    down the walkway from the door."""
    return max(CENTRE_WALK, (max(featured, 1) - 1) * STAGE_PITCH)


def stage_half_width(featured):
    """Half the stage's width for `featured` cabinets side by side."""
    return max(STAGE_HALF_WIDTH, (max(featured, 1) - 1) * STAGE_PITCH / 2 + STAGE_MARGIN + -FOOTPRINT[0])


def stage_spots(featured, z):
    """(position, facing angle) for `featured` cabinets on the stage at depth
    z: centred, left to right (as seen from the door) in their order, the
    outer ones turned a little towards the middle of the room."""
    out = []
    for i in range(featured):
        x = (i - (featured - 1) / 2) * STAGE_PITCH
        out.append(((x, STAGE_HEIGHT, z), -x * STAGE_FAN))
    return out


def _lcg(seed):
    state = seed
    while True:
        state = (state * 1103515245 + 12345) % 2147483648
        yield state / 2147483648


# The carpet's shapes (carpet_pattern()): kind codes, and how many of each.
CARPET_KINDS = {"dot": 0, "ring": 1, "triangle": 2, "zigzag": 3, "star": 4}
CARPET_COUNTS = (("zigzag", 14), ("ring", 12), ("triangle", 12), ("star", 8), ("dot", 70))


def carpet_pattern(size=256, seed=11):
    """A classic arcade carpet: neon squiggles, rings, triangles, stars and
    confetti on the carpet colour, the same in the README picture and the
    page. [kind, x, y, size, turn (radians), colour index] in a size x size
    tile that wraps (hall.js carpet(), make_hall_media.py carpet())."""
    rnd = _lcg(seed)
    out = []
    for kind, count in CARPET_COUNTS:
        for _ in range(count):
            x, y, s, a, k = (next(rnd) for _ in range(5))
            scale = {"dot": 1.4 + s * 1.6, "ring": 6 + s * 4, "triangle": 9 + s * 6, "zigzag": 18 + s * 14,
                     "star": 6 + s * 3}[kind]
            out.append([CARPET_KINDS[kind], round(x * size, 1), round(y * size, 1), round(scale, 1),
                        round(a * 2 * math.pi, 3), int(k * len(STYLE["carpetDots"]))])
    return out


def ceiling_tile_size():
    """Metres per ceiling texture tile: two by two suspended-ceiling tiles."""
    return 1.2


def floor_plan(rest):
    """(islands, cabinets per half row) for `rest` non-featured cabinets: up
    to four islands of two back-to-back rows, each row split in two by the
    centre walkway, so a hall of 30 is two islands of rows of four a side."""
    if rest <= 0:
        return 0, 0
    islands = min(4, max(1, -(-rest // 16)))
    per = -(-rest // (islands * 4))
    while per > MAX_PER_HALF_ROW and islands < 4:
        islands += 1
        per = -(-rest // (islands * 4))
    return islands, per


def _island_centre(j):
    """z of island j's spine (between its back-to-back rows)."""
    half = BACK_GAP / 2 + -FOOTPRINT[1]  # spine to a cabinet's origin
    depth = 2 * (half + FOOTPRINT[3])  # front face to front face
    return -(half + FOOTPRINT[3]) - j * (depth + AISLE)


def _row_offset():
    return BACK_GAP / 2 + -FOOTPRINT[1]


def placements(count, featured=0):
    """(position, facing angle) for the `featured` cabinets (on the stage)
    then the rest, most played first. The rest fill the island nearest the door first, its front
    row (facing the door) then its back row, each row from the centre
    walkway outwards, alternating left and right."""
    if count <= 0:
        return []
    featured = min(max(featured, 0), count)
    rest = count - featured
    walk = centre_walk(featured)
    islands, per = floor_plan(rest)
    spots = []
    for j in range(islands):
        zc = _island_centre(j)
        for facing in (1, -1):  # front row faces the door (+z), back row the stage
            z = zc + facing * _row_offset()
            angle = 0.0 if facing > 0 else math.pi
            for k in range(per):
                x = walk / 2 + FOOTPRINT[2] + k * ROW_PITCH
                for side in (-1, 1):
                    spots.append(((side * x, 0.0, z), angle))
    stage = _stage(islands)
    return stage_spots(featured, stage["cabinetZ"]) + spots[:rest]


def _stage(islands):
    """Where the stage and the back wall are, for a floor of `islands`."""
    last = _island_centre(max(islands, 1) - 1)
    back_face = last - _row_offset() - FOOTPRINT[3]
    front = back_face - STAGE_GAP
    back_wall = front - STAGE_DEPTH - 0.2
    return {"front": front, "back": back_wall + 0.2, "wall": back_wall,
            "cabinetZ": front - FOOTPRINT[3] - 0.7}


def _box(lo, hi, colour, unlit=False):
    return {"lo": [round(v, 4) for v in lo], "hi": [round(v, 4) for v in hi],
            "colour": [round(v, 4) for v in colour], "unlit": unlit}


def room_for(count, style=None, featured=0):
    """The room around `count` cabinets, `featured` of them on the stage: its size, props (plain boxes, drawn
    by both the README tool and the page), signs, lights, the obstacles a
    visitor collides with besides the cabinets, and where a visitor starts.
    `style` replaces STYLE (a season's tint: arcade.seasons.style)."""
    st = style or STYLE
    featured = min(max(featured, 0), max(count, 0))
    islands, per = floor_plan(max(count - featured, 0))
    sx = stage_half_width(featured)
    half_width = max(centre_walk(featured) / 2 + max(per, 2) * ROW_PITCH + SIDE_WALK, sx + 0.4 + SIDE_WALK)
    stage = _stage(islands)
    near, far, h = ENTRY, stage["wall"], HALL_HEIGHT
    # Square it up a little: never much narrower than it is deep.
    half_width = round(max(half_width, (near - far) * 0.42), 4)
    props, signs, lights, obstacles = [], [], [], []

    # The stage: a raised, lit platform for the featured games, with a curtain behind.
    props.append(_box((-sx, 0, stage["back"]), (sx, STAGE_HEIGHT, stage["front"]), (0.36, 0.17, 0.12)))
    props.append(_box((-sx, STAGE_HEIGHT - 0.06, stage["front"]), (sx, STAGE_HEIGHT - 0.02, stage["front"] + 0.03),
                      (1.0, 0.72, 0.30), unlit=True))
    props.append(_box((-sx - 0.4, 0, far + 0.02), (sx + 0.4, 3.6, far + 0.12), (0.46, 0.08, 0.12)))
    obstacles.append([-sx, far - 1.0, sx, stage["front"]])  # to (and past) the wall: no way round behind
    if featured:
        signs.append({"text": "FEATURED", "x": 0.0, "y": 3.25, "z": far + 0.14, "w": 2.6, "h": 0.5,
                      "facing": 1, "colour": [1.0, 0.78, 0.36]})

    # The change and prize counter, left of the door, with a prize wall behind it.
    cx0, cx1 = -DOOR_HALF_WIDTH - 5.2, -DOOR_HALF_WIDTH - 1.4
    cz0, cz1 = near - 2.0, near - 1.25
    props.append(_box((cx0, 0, cz0), (cx1, 1.0, cz1), (0.55, 0.12, 0.20)))
    props.append(_box((cx0 - 0.03, 1.0, cz0 - 0.03), (cx1 + 0.03, 1.06, cz1 + 0.03), (0.93, 0.80, 0.58)))
    props.append(_box((cx0, 0.94, cz0 - 0.02), (cx1, 0.97, cz0), (1.0, 0.76, 0.32), unlit=True))
    props.append(_box((cx1, 0, cz1), (cx1 + 0.05, 1.0, near), (0.55, 0.12, 0.20)))  # its end, to the wall
    props.append(_box((cx0, 0, near - 0.45), (cx1, 2.3, near), (0.30, 0.20, 0.16)))  # prize shelves
    prize = [(0.98, 0.36, 0.52), (0.99, 0.80, 0.25), (0.35, 0.80, 0.95), (0.55, 0.90, 0.40), (0.72, 0.50, 1.0)]
    for row, y in enumerate((0.75, 1.3, 1.85)):
        x, k = cx0 + 0.25, row
        while x < cx1 - 0.3:
            w = 0.22 + 0.08 * ((k * 7) % 3)
            props.append(_box((x, y, near - 0.62), (x + w, y + 0.18 + 0.06 * (k % 2), near - 0.45),
                              prize[k % len(prize)]))
            x += w + 0.12
            k += 1
    for y in (0.72, 1.27, 1.82):
        props.append(_box((cx0, y - 0.04, near - 0.66), (cx1, y, near - 0.45), (0.40, 0.27, 0.20)))
    # Plush prizes along the top of the prize shelves, the big ones.
    things = []
    plush = [(0.95, 0.55, 0.70), (0.62, 0.42, 0.25), (0.98, 0.86, 0.40), (0.55, 0.78, 0.98), (0.75, 0.55, 0.95)]
    x, k = cx0 + 0.3, 0
    while x < cx1 - 0.2:
        things.append({"part": "plush", "x": round(x, 4), "y": 2.3, "z": round(near - 0.25, 4), "angle": round(math.pi, 6),
                       "colour": list(plush[k % len(plush)])})
        x += 0.42
        k += 1
    obstacles.append([cx0, cz0, cx1 + 0.05, near])
    signs.append({"text": "CHANGE \u00b7 PRIZES", "x": (cx0 + cx1) / 2, "y": 2.75, "z": near - 0.44, "w": 3.2,
                  "h": 0.55, "facing": -1, "colour": [1.0, 0.80, 0.30]})

    # The door, lit, and a welcome mat.
    props.append(_box((-DOOR_HALF_WIDTH - 0.12, 0, near - 0.06), (DOOR_HALF_WIDTH + 0.12, DOOR_HEIGHT + 0.12, near),
                      (0.85, 0.62, 0.30)))
    props.append(_box((-DOOR_HALF_WIDTH, 0, near - 0.08), (DOOR_HALF_WIDTH, DOOR_HEIGHT, near - 0.06),
                      (0.98, 0.86, 0.62), unlit=True))
    props.append(_box((-1.2, 0, near - 2.2), (1.2, 0.012, near - 0.1), (0.50, 0.12, 0.16)))
    # Over the door, in neon (drawn as tubes on a dark board, with a glow).
    signs.append({"text": "ARCADE", "x": 0.0, "y": DOOR_HEIGHT + 0.62, "z": near - 0.08, "w": 3.0, "h": 0.78,
                  "facing": -1, "colour": [0.66, 0.54, 1.0], "neon": True})

    # The ceiling: lit panels in a grid, a warm light under each other one.
    xs = []
    x = -half_width + 2.0
    while x <= half_width - 1.9:
        xs.append(round(x, 4))
        x += 3.2
    zs = []
    z = near - 1.6
    while z >= far + 1.4:
        zs.append(round(z, 4))
        z -= 3.0
    for i, z in enumerate(zs):
        for k, x in enumerate(xs):
            props.append(_box((x - 0.7, h - 0.04, z - 0.35), (x + 0.7, h - 0.01, z + 0.35), st["panel"], unlit=True))
            # Its frame: a rim of dark metal round it, seen from below.
            props.append(_box((x - 0.76, h - 0.032, z - 0.41), (x + 0.76, h - 0.005, z + 0.41), (0.16, 0.15, 0.17)))
            if (i + k) % 2 == 0:
                lights.append([x, h - 0.5, z, 6.5] + st["light"] + [0.9])
    # Two broad fills first (always kept, whatever the light budget), then
    # the stage's spotlights, then the panels.
    fills = [[0.0, h - 0.4, near - 4.0, 16.0] + st["light"] + [0.8],
             [0.0, h - 0.4, (near + far) / 2 - 2.0, 16.0] + st["light"] + [0.8]]
    spread = max(1.4, (featured - 1) * STAGE_PITCH / 2)
    spots = [[x, 3.4, stage["cabinetZ"] + 1.6, 5.0, 1.0, 0.85, 0.62, 2.2] for x in (-spread, spread)]
    lights = fills + spots + lights

    # Stools, tucked under the control deck of every third cabinet, to the
    # left so the coin door shows. Each has its own collider; the walkways
    # stay at least 2.5 m wide.
    for k, (pos, angle) in enumerate(placements(count, featured)):
        if k < featured or (k - featured) % 3 != 1:
            continue
        f = (math.sin(angle), math.cos(angle))
        x = pos[0] + f[0] * hall_model.STOOL_Z + f[1] * hall_model.STOOL_X
        z = pos[2] + f[1] * hall_model.STOOL_Z - f[0] * hall_model.STOOL_X
        things.append({"part": "stool", "x": round(x, 4), "y": 0.0, "z": round(z, 4), "angle": round(angle, 6)})
        r = hall_model.STOOL_RADIUS
        obstacles.append([x - r, z - r, x + r, z + r])
    return {
        "halfWidth": half_width,
        "height": h,
        "near": near,
        "far": round(far, 4),
        "door": [-DOOR_HALF_WIDTH, DOOR_HALF_WIDTH, DOOR_HEIGHT],
        "stage": {"halfWidth": round(sx, 4), "height": STAGE_HEIGHT,
                  "front": round(stage["front"], 4), "back": round(stage["back"], 4)},
        "spawn": {"x": 0.0, "z": round(near - 1.4, 4), "yaw": round(math.pi / 2, 6)},
        "props": props,
        "things": things,
        "thingParts": hall_model.things(),
        "ceilingTile": ceiling_tile_size(),
        "signs": signs,
        # The Hall of Fame: a board on the wall right of the door, across from
        # the counter, that hall.js fills with each leaderboard's best score.
        "fame": {"x": round(DOOR_HALF_WIDTH + 3.3, 4), "y": 1.95, "z": round(near - 0.04, 4), "w": 2.9, "h": 1.8,
                 "facing": -1},
        "lights": [[round(v, 4) for v in l] for l in lights],
        "obstacles": [[round(v, 4) for v in o] for o in obstacles],
        "style": dict(st, pattern=carpet_pattern()),
    }


def layout_key(slugs):
    """The layout key (RFC 0030 §1): a short hash of the cabinets' slugs in
    placement order. Cabinets are placed by plays, so two halls with the same
    key have every cabinet in the same place; walk replays and presence carry
    it so a position can be re-anchored to its cabinet when the hall moved."""
    return hashlib.sha256("\n".join(slugs).encode("utf-8")).hexdigest()[:16]


def layout(games, style=None):
    """The hall as plain data (JSON-ready): the room and one entry per
    cabinet, in placement order. `games` are /api/games entries; `style`
    is passed to room_for."""
    ordered = order(games)
    featured = sum(1 for game in ordered if is_featured(game))
    spots = placements(len(ordered), featured)
    cabinets = []
    for game, (pos, angle) in zip(ordered, spots):
        cabinets.append(
            {
                "slug": game["slug"],
                "title": game.get("title") or game["slug"],
                "repo": game["repo"],
                "url": game.get("url"),
                "isolation": bool(game.get("isolation")),
                "deployed": game.get("current") is not None,
                "plays": game.get("plays") or 0,
                "colour": list(org_colour(game["repo"])),
                "x": round(pos[0], 4),
                "y": round(pos[1], 4),
                "z": round(pos[2], 4),
                "angle": round(angle, 6),
                "featured": is_featured(game),
                "added": game.get("added"),
                "tags": list(game.get("tags") or ()),
                "engine": game.get("engine") or "other",
                # Who made it, when the registry names someone; the card says "by <author>".
                "author": game.get("author"),
            }
        )
        # What the hall's "Find a game" looks in: the list page's own search text,
        # so both find the same games for the same words (hall-finder.js).
        cabinets[-1]["search"] = filters.search_text(cabinets[-1])
    return {
        "room": room_for(len(ordered), style, featured),
        "cabinet": {
            "model": hall_model.model(),
            "footprint": list(FOOTPRINT),
            "screen": list(SCREEN),
            "marquee": list(MARQ),
            "body": list(BODY),
            "trim": list(TRIM),
            "bezel": list(BEZEL),
            "sideShade": SIDE_SHADE,
        },
        "cabinets": cabinets,
        "layoutKey": layout_key([c["slug"] for c in cabinets]),
    }


# --------------------------------------------------------------------------
# Serving the walkable hall (https://play.<base>/hall/)

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hall_assets")
POSTERS = os.path.join(ASSETS, "posters")
# Link-preview cards (tools/make_hall_cards.py): cards/hall.jpg for the hall,
# cards/<slug>.jpg for /hall/?at=<slug>.
CARDS = os.path.join(ASSETS, "cards")
CARD_WIDTH, CARD_HEIGHT = 1200, 630
# Trailer clips (tools/make_hall_clips.py): clips/<slug>.mp4, played on a
# cabinet's screen when a visitor stands near it.
CLIPS = os.path.join(ASSETS, "clips")
_ASSET_NAME = re.compile(r"^(?:posters/|cards/|clips/)?[a-z0-9][a-z0-9._-]{0,80}$")
EMBED_MODES = ("on", "off")
# One line per game for the card at a cabinet (tools/make_hall_blurbs.py).
BLURBS = os.path.join(ASSETS, "blurbs.json")
BLURB_MAX = 140


def trim_blurb(text, limit=BLURB_MAX):
    """One line, at most `limit` characters, cut at a word with an ellipsis."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:.-")
    return cut + "\u2026"


_blurbs = {"mtime": None, "data": {}}


def blurbs():
    """slug -> blurb, from blurbs.json (re-read when it changes; {} if absent or unreadable)."""
    try:
        mtime = os.stat(BLURBS).st_mtime_ns
    except OSError:
        return {}
    if _blurbs["mtime"] != mtime:
        try:
            with open(BLURBS, encoding="utf-8") as f:
                data = json.load(f)
            _blurbs["data"] = {k: trim_blurb(v) for k, v in data.items() if isinstance(v, str)}
        except (OSError, ValueError):
            _blurbs["data"] = {}
        _blurbs["mtime"] = mtime
    return _blurbs["data"]


def csp(domain):
    """The hall page's Content-Security-Policy: everything from this origin,
    WebAssembly compiled from it, frames only from a game's own host, and
    requests to arcade-social (likes and boards on the card) at api.<domain>."""
    return (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; connect-src 'self' https://api.%s; frame-src https://*.%s; base-uri 'none'; "
        "form-action 'none'; object-src 'none'" % (domain, domain)
    )


def etag(path):
    """A file's tag: its size and modification time, so a rebuilt file is
    fetched again and an unchanged one answers 304."""
    st = os.stat(path)
    return "hall-%x-%x" % (st.st_size, st.st_mtime_ns)


def asset_path(name):
    """The file for /hall/<name>, or None. Only plain names (and posters/<name>, cards/<name>)."""
    if not _ASSET_NAME.match(name) or ".." in name:
        return None
    path = os.path.join(ASSETS, *name.split("/"))
    return path if os.path.isfile(path) else None


NEW_DAYS = 14


def is_new(added, now=None):
    """Whether a game `added` (/api/games' ISO 8601 UTC time, or None) joined
    the arcade in the last NEW_DAYS days, at `now` (default: this moment)."""
    if not added:
        return False
    try:
        when = datetime.datetime.strptime(added[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return False
    if now is None:
        now = datetime.datetime.now(datetime.timezone.utc)
    age = now - when
    return datetime.timedelta(0) <= age < datetime.timedelta(days=NEW_DAYS)


def notes_blurb(notes):
    """A cabinet's line from its release notes ({"text": ...} or None), or None."""
    if not isinstance(notes, dict) or not notes.get("text"):
        return None
    from arcade.remote import first_sentence

    line = first_sentence(notes["text"], BLURB_MAX)
    return trim_blurb(line) if line else None


def served_layout(games, embed, season=None, now=None, chosen=None, fetched=None):
    """layout.json: the layout, plus each cabinet's poster when arcade has
    one, whether it is new (a NEW ribbon on its marquee: added in the last
    NEW_DAYS days, at `now`), and whether games are played in a frame (embed)
    and whether the hall may reload itself to match a game's isolation
    (modes). The season in force at `now` in Denver (or the one `season`
    names: ?season=) tints the lights and adds its decor (arcade.seasons).

    `chosen` (an arcade.filters.Filter, from ?tag=, ?org=, ?engine=) marks
    each cabinet `lit` or not: hall.js darkens the ones that do not match. The
    layout itself never changes with it (no cabinet moves, no walkway
    narrows), so a filtered hall is the same room with some screens off.
    doc["filter"] says what was asked for: None when nothing was.

    A cabinet registered since the hall's media tools last ran still gets a
    screen and a line: `fetched(slug, urls)` (arcade.remote, through the
    server) gives the URL of its trailer still fetched from
    danielstephenson.dev, or None (hall.js then letters a title card), and a
    game with no blurb takes the first sentence of its release notes (an
    /api/games entry's `notes`), when it has some."""
    which = seasons.pick(now, season)
    doc = layout(games, seasons.style(which, STYLE))
    lines = blurbs()
    notesBySlug = {game["slug"]: game.get("notes") for game in games}
    for cabinet in doc["cabinets"]:
        cabinet["new"] = is_new(cabinet.get("added"), now)
        cabinet["org"] = cabinet["repo"].split("/")[0]
        cabinet["blurb"] = lines.get(cabinet["slug"]) or notes_blurb(notesBySlug.get(cabinet["slug"]))
        has = os.path.isfile(os.path.join(POSTERS, cabinet["slug"] + ".jpg"))
        cabinet["poster"] = "posters/%s.jpg" % cabinet["slug"] if has else None
        if not has and fetched is not None:
            cabinet["poster"] = fetched(cabinet["slug"], poster_urls(cabinet))
        # Its side art (tools/make_hall_posters.py), else the panels are its organisation's colour.
        side = os.path.isfile(os.path.join(POSTERS, cabinet["slug"] + ".side.jpg"))
        cabinet["side"] = "posters/%s.side.jpg" % cabinet["slug"] if side else None
        # Its trailer clip, for the screen when a visitor is near (else the poster stays).
        clip = os.path.isfile(os.path.join(CLIPS, cabinet["slug"] + ".mp4"))
        cabinet["clip"] = "clips/%s.mp4" % cabinet["slug"] if clip else None
    lit = 0
    for cabinet in doc["cabinets"]:
        cabinet["lit"] = chosen.matches(cabinet) if chosen is not None and chosen.active else True
        lit += cabinet["lit"]
    if chosen is not None and chosen.active:
        doc["filter"] = {
            "query": chosen.query(sort=None),
            "summary": chosen.summary(),
            "lit": lit,
            "of": len(doc["cabinets"]),
        }
    else:
        doc["filter"] = None
    doc["embed"] = bool(embed)
    doc["modes"] = True
    return seasons.dress(doc, which)


# --------------------------------------------------------------------------
# The page, with its link-preview tags

SHARE_MARK = "<!--share-meta-->"
SOCIAL_MARK = "<!--social-meta-->"
TITLE = "Arcade Hall"
DESCRIPTION = (
    "Walk the arcade: one cabinet per browser game on play.danielstephenson.dev. Walk up to one and play it."
)
HALL_CARD_ALT = (
    "The arcade hall seen from its door: islands of lit arcade cabinets on a confetti carpet, each screen "
    "showing a game, and Roam on a stage at the back, rendered in 3D with Strata. Over it: The Arcade Hall "
    "and play.danielstephenson.dev/hall."
)
_files = {}


def _read(path):
    """A file's bytes and a short hash of them, re-read when it changes."""
    st = os.stat(path)
    key = (st.st_size, st.st_mtime_ns)
    cached = _files.get(path)
    if cached is None or cached[0] != key:
        with open(path, "rb") as f:
            data = f.read()
        cached = (key, data, hashlib.sha256(data).hexdigest()[:12])
        _files[path] = cached
    return cached[1], cached[2]


def card(slug=None):
    """(path under /hall/, short hash) of the card for a cabinet, or of the
    hall's when the cabinet has none (or no slug is given)."""
    name = "%s.jpg" % slug if slug and _ASSET_NAME.match(slug) else None
    if name is None or not os.path.isfile(os.path.join(CARDS, name)):
        name = "hall.jpg"
    return "cards/" + name, _read(os.path.join(CARDS, name))[1]


def share_meta(domain, slug=None, title=None):
    """The og:* and twitter:* tags for /hall/, or for /hall/?at=<slug> when a
    game is named (its title, its blurb, its own card if it has one)."""
    escape = html.escape
    base = "https://%s/hall/" % domain
    if slug:
        name = title or slug
        page_title = "%s, in the Arcade Hall" % name
        blurb = trim_blurb(blurbs().get(slug) or "%s has a cabinet in the arcade." % name, 100)
        if not blurb.endswith((".", "!", "?", "\u2026")):
            blurb += "."
        description = blurb + " Walk up to its cabinet in the arcade hall and play it."
        url = base + "?at=" + quote(slug)
    else:
        page_title, description, url = TITLE, DESCRIPTION, base
    path, version = card(slug)
    if path == "cards/hall.jpg":
        alt = HALL_CARD_ALT
    else:
        alt = "The %s arcade cabinet in the hall, its screen showing the game, rendered in 3D with Strata." % name
    image = "%s%s?v=%s" % (base, path, version)
    values = {k: escape(v) for k, v in (("title", page_title), ("description", description), ("url", url),
                                        ("image", image), ("alt", alt))}
    values.update(width=CARD_WIDTH, height=CARD_HEIGHT)
    return (
        '<meta property="og:type" content="website">\n'
        '<meta property="og:site_name" content="Play">\n'
        '<meta property="og:title" content="%(title)s">\n'
        '<meta property="og:description" content="%(description)s">\n'
        '<meta property="og:url" content="%(url)s">\n'
        '<meta property="og:image" content="%(image)s">\n'
        '<meta property="og:image:type" content="image/jpeg">\n'
        '<meta property="og:image:width" content="%(width)d">\n'
        '<meta property="og:image:height" content="%(height)d">\n'
        '<meta property="og:image:alt" content="%(alt)s">\n'
        '<meta name="twitter:card" content="summary_large_image">\n'
        '<meta name="twitter:title" content="%(title)s">\n'
        '<meta name="twitter:description" content="%(description)s">\n'
        '<meta name="twitter:image" content="%(image)s">\n'
        '<meta name="twitter:image:alt" content="%(alt)s">'
    ) % values


def social_meta(domain):
    """Where hall-social.js finds arcade-social: https://api.<domain>."""
    return '<meta name="arcade-social" content="https://api.%s">' % html.escape(domain)


def page(domain, slug=None, title=None):
    """index.html as UTF-8 bytes, its link-preview tags and arcade-social's URL filled in."""
    text = _read(os.path.join(ASSETS, "index.html"))[0].decode("utf-8")
    text = text.replace(SHARE_MARK, share_meta(domain, slug, title), 1)
    return text.replace(SOCIAL_MARK, social_meta(domain), 1).encode("utf-8")
