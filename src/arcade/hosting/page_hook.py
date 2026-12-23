# @author Daniel McCoy Stephenson
"""The page hook: what arcade adds to a game's index page as it serves it.

Pure: bytes in, bytes out. The stored bundle is never touched; only the
response changes (arcade.pages does the reading and caching, arcade.server
the sending).

To add something to every game page:

  a script   put <name>.js in src/arcade/page/ and add <name> to MODULES,
             which serves it at ROUTE + "<name>.js" on every game's host, and
             its tag to scriptTags(). What it needs to know goes in the tag's
             data-arcade-* attributes (document.currentScript.dataset).
  head tags  return more bytes from headTags(), which gets the Game, the page
             (previewTags() adds og:image only when the page has none) and
             the game's one-line description, if arcade has one.
             Values from the registry must be escaped.

Nothing here may make a page unusable: a page this cannot read safely is
returned as it was.
"""

import html
import re

# A reserved directory on every game's host: arcade answers its own names in it
# and nothing else, so a game's other files are never shadowed.
ROUTE = "/__arcade__/"
MODULES = ("back-link", "real-play", "loading")

# The portal's preview picture of each game, 1200x630, drawn there for its own
# game pages. Linked, not copied: arcade has 64 MB of memory.
PREVIEW = "https://danielstephenson.dev/og/%s.png"
# The portal's name for a game where it is not the slug; None: it has no picture.
PREVIEW_NAMES = {
    "cave": "cave-console-game",
    "dice": "simple-dice-throw",
    "frog-hopper": "frog-hopper-2d",
    "mycelium": None,
    "rock-paper-scissors": "rock-paper-scissors-2d",
    "simplefight": "simple-fight",
    "tic-tac-toe-java": "tic-tac-toe-console-game",
    "tic-tac-toe-sdl": "tic-tac-toe-using-sdl",
    "tic-tac-toe-web": "tic-tac-toe-web-app",
}

# Games that draw words on their canvas where the way back would go, which its
# script cannot see: the corner to try first instead.
BACK_LINK_CORNERS = {"forward-one": "top right"}

_SPACE = re.compile(rb"[ \t\r\n\f]*")
# A tag from its name to its closing ">", with quoted attribute values (which
# may hold ">") taken whole. The alternatives cannot match the same text, so an
# unterminated tag fails quickly.
_TAG = re.compile(rb"<(/?)([A-Za-z][^ \t\r\n\f/>]*)(?:=\s*(?:\"[^\"]*\"|'[^']*')|=(?!\s*[\"'])|[^>=])*>")
_EMPTY_HEAD = (b"meta", b"link", b"base")
_WHOLE_HEAD = (b"title", b"style", b"noscript", b"template")


def insertionPoint(page):
    """Where in `page` head content of arcade's own goes: before the first
    script, or where the head ends (stated or implied). Never before a doctype
    (that would put the page in quirks mode), never inside a comment, a title
    or a style. None when the page is not ASCII-compatible or does not end
    what it opens."""
    if page.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in page[:1024]:
        return None  # UTF-16 or not text
    position = 3 if page.startswith(b"\xef\xbb\xbf") else 0
    while True:
        position = _SPACE.match(page, position).end()
        if page.startswith(b"<!--", position):
            end = page.find(b"-->", position + 2)
            if end < 0:
                return None
            position = end + 3
            continue
        if page.startswith((b"<!", b"<?"), position):
            end = page.find(b">", position)
            if end < 0:
                return None
            position = end + 1
            continue
        tag = _TAG.match(page, position)
        if tag is None or tag.group(1):
            return position  # text, the end of the page, </head>
        name = tag.group(2).lower()
        if name in (b"html", b"head") or name in _EMPTY_HEAD:
            position = tag.end()
        elif name in _WHOLE_HEAD:
            closing = re.compile(rb"</" + name + rb"[^>]*>", re.I).search(page, tag.end())
            if closing is None:
                return None
            position = closing.end()
        else:
            return position  # <script>, <body>, or the body's first element


def _has(page, name):
    """Does `page` carry a <meta> for `name` (property= or name=, any quoting)?"""
    pattern = rb"<meta\s(?:\"[^\"]*\"|'[^']*'|[^>\"'])*?(?:property|name)\s*=\s*[\"']?" + re.escape(name.encode("ascii")) + rb"[\"'\s/>]"
    return re.search(pattern, page, re.I) is not None


def previewTags(game, page, blurb=None):
    """The link-preview tags `page` lacks: what a chat or a feed shows for a
    link to the game. A tag the game sets itself is never repeated."""
    values = [("property", "og:type", "website"), ("property", "og:title", game.title)]
    if blurb:
        values += [("name", "description", blurb), ("property", "og:description", blurb)]
    picture = _picture(game)
    if picture and not _has(page, "og:image"):
        values += [
            ("property", "og:image", picture),
            ("property", "og:image:width", "1200"),
            ("property", "og:image:height", "630"),
            ("property", "og:image:alt", game.title),
            ("name", "twitter:card", "summary_large_image"),
        ]
    return "".join(
        '<meta %s="%s" content="%s">' % (kind, key, html.escape(value, quote=True))
        for kind, key, value in values
        if not _has(page, key)
    )


def isPygbag(page):
    """Was `page` built by pygbag, with the elements its loading screen has?"""
    return b"pythons.js" in page and b'id="infobox"' in page


def _scriptTag(name, defer=True, **data):
    """A tag for one of arcade's scripts; data-arcade-* attributes with no value are left out."""
    attributes = "".join(
        ' data-arcade-%s="%s"' % (key, html.escape(value, quote=True)) for key, value in data.items() if value
    )
    return '<script%s src="%s%s.js"%s></script>' % (" defer" if defer else "", ROUTE, name, attributes)


def _picture(game):
    """The address of the portal's picture of `game`, or None."""
    name = PREVIEW_NAMES.get(game.slug, game.slug)
    return PREVIEW % name if name else None


def scriptTags(game, page):
    tags = [
        _scriptTag("back-link", game=game.slug, corner=BACK_LINK_CORNERS.get(game.slug)),
        _scriptTag("real-play", game=game.slug),
    ]
    if isPygbag(page):
        # Not deferred: it covers pygbag's own loading screen from the start.
        tags.append(_scriptTag("loading", defer=False, title=game.title, picture=_picture(game)))
    return "".join(tags)


def headTags(game, page, blurb=None):
    """The bytes arcade adds to `game`'s page."""
    # Character references, so the page's own encoding does not matter.
    return (previewTags(game, page, blurb) + scriptTags(game, page)).encode("ascii", "xmlcharrefreplace")


def inject(game, page, blurb=None):
    """`page` with arcade's tags added, or `page` itself if there is no safe
    place for them."""
    at = insertionPoint(page)
    if at is None:
        return page
    return page[:at] + headTags(game, page, blurb) + page[at:]
