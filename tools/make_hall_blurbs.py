#!/usr/bin/env python3
"""Writes the walkable hall's one-line blurbs: src/arcade/hall_assets/blurbs.json.

One line per game in the live registry: its public GitHub repository's
description, read from the unauthenticated GitHub API (so only public
repositories are ever read), trimmed to BLURB_MAX characters at a word.
The hall shows it on the card that appears at a cabinet. A game whose
repository has no description gets none, unless OVERRIDES has a line for it.

OVERRIDES holds lines written from a game's own README, for a game whose
description cannot be read (the repository is not public) or does not say
what the game is. An override wins over the description.

    python3 tools/make_hall_blurbs.py

Standard library only.
"""
import json
import os
import sys
import urllib.error
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))

from arcade import hall  # noqa: E402

REGISTRY = "https://play.danielstephenson.dev/api/games"
API = "https://api.github.com/repos/{}"

OVERRIDES = {
    "forward-one": "A whitewater rhythm racer: paddle on the guide's calls, forward or back, past rocks and strainers until the river takes you.",
    "museum": "A walkable 3D museum of the public repositories in five GitHub organisations, one hall per year since 2016.",
    "mycelium": "A walkable 3D map of how the projects relate: which libraries, engines and tools each one is built on.",
    "p32": "The P32, a small 32-bit RISC computer, shown as a live 3D board: watch its processor, caches and memory work.",
    "primordial-rise": "The browser demo of Primordial Rise, built on the Strata engine.",
    "simplefight": "Two fighters trade punches of random strength until one of them drops.",
    "slow-printer": "Prints text one letter at a time, like a game's dialogue box.",
    "tugline": "Fly a salvage tug with a heavy head swinging from a chain: you steer the tug, and the head follows on its own path.",
}


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "arcade-hall-blurbs", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def main():
    games = get_json(REGISTRY)["games"]
    out = {}
    for game in sorted(games, key=lambda g: g["slug"]):
        if game["slug"] in OVERRIDES:
            out[game["slug"]] = hall.trim_blurb(OVERRIDES[game["slug"]])
            continue
        try:
            repo = get_json(API.format(game["repo"]))
        except urllib.error.HTTPError as e:
            print("%s: %s %s, no blurb" % (game["slug"], game["repo"], e.code))
            continue
        if repo.get("private"):
            continue
        text = hall.trim_blurb(repo.get("description") or "")
        if text:
            out[game["slug"]] = text
            print("%s: %s" % (game["slug"], text))
    with open(hall.BLURBS, "w") as f:
        json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    print("wrote %s (%d blurbs)" % (os.path.relpath(hall.BLURBS, ROOT), len(out)))


if __name__ == "__main__":
    main()
