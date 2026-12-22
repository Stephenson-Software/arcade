# @author Daniel McCoy Stephenson
"""The page hook: what arcade adds to a game's index page as it serves it.

Pure: bytes in, bytes out. The stored bundle is never touched; only the
response changes (arcade.pages does the reading and caching, arcade.server
the sending).

To add something to every game page:

  a script   put <name>.js in src/arcade/page/ and add <name> to MODULES. It
             is served at ROUTE + "<name>.js" on every game's host and loaded
             with `defer`; the game's slug is in its tag's data-arcade-game
             attribute (document.currentScript.dataset.arcadeGame).
  head tags  return more bytes from headTags(), which gets the Game and the
             page (so it can add, say, og:image only when the page has none).
             Values from the registry must be escaped.

Nothing here may make a page unusable: a page this cannot read safely is
returned as it was.
"""

import html
import re

# A reserved directory on every game's host: arcade answers its own names in it
# and nothing else, so a game's other files are never shadowed.
ROUTE = "/__arcade__/"
MODULES = ("real-play",)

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


def headTags(game, page):
    """The bytes arcade adds to `game`'s page."""
    slug = html.escape(game.slug, quote=True)
    return "".join(
        '<script defer src="%s%s.js" data-arcade-game="%s"></script>' % (ROUTE, name, slug) for name in MODULES
    ).encode("utf-8")


def inject(game, page):
    """`page` with arcade's tags added, or `page` itself if there is no safe
    place for them."""
    at = insertionPoint(page)
    if at is None:
        return page
    return page[:at] + headTags(game, page) + page[at:]
