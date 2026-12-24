# Changelog

All notable changes to this project are documented in this file. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.0.0/), and the project uses semantic versioning.

## [Unreleased]

## [0.6.16] - 2026-12-23

### Added

- A loading screen for the Pygame games: the game's picture and a progress bar instead of blue on green.
- arcade's own copy of the Pygame runtime, fetched and checked when the image is built and shared by every
  Pygame game, so they no longer depend on another site and a browser downloads the runtime once.
- A way back on every game's opening screen: a small link to the hall for a visitor who came from it, to
  the list of games for everyone else. It avoids the game's controls, keeps off the game's name (as an
  arrow alone where there is no room for words) and goes at the first press. A game
  with an arcade link of its own keeps that one.
- Link previews for games that had none: a title, a description and the portal's picture, added to the
  page as it is served. Tags a game sets itself are left alone.
- A page hook: arcade adds its own script to each game's index page as it serves it, with no change to
  the stored bundle. `ARCADE_PAGE_HOOK=off` turns it off. `/__arcade__/` is now reserved on game hosts.
- A real-play count, measured only: once per visitor per game per UTC day, the first key press, pointer
  or touch press or gamepad button. It is kept apart from plays, is not served or used for ordering, and
  is read with `python -m arcade real-plays`.

- Daily totals of what a real play goes on to do: 1, 5 and 15 minutes of play, where the page was opened
  from, whether the browser had played the game before, and milestones a game announces and
  `milestones.json` lists. No identifier, nothing served; Do Not Track and Global Privacy Control turn
  it off.
- Every day's totals are kept for good in `.play-history-<year>.json`, beside the 35-day counts.
- `POST /numbers` on the internal hostname: a page of current numbers for the owner, which arcade-social shows
  to a signed-in operator. No public host answers it.
- `python -m arcade weekly-report`: each game's week beside the one before, as an HTML page; with
  `export-plays` for its numbers and `check-milestones` for the new file.
- The hall tells a game that it sent the visitor.

### Changed

- The weekly report and the numbers page show a dash, or "not measured", for what was not counted that
  week, instead of a zero that reads as nobody having played.
- Clearer hall clips for Belfry Bats, Casework, Mimicking Animation, SimpleFight and Slow Printer.
- A game's index page with the script added is compressed with gzip on the way out; the bundle's own
  `.br` or `.gz` of it is no longer sent.
- The hall's cabinets that had no clip, blurb or poster have them now (Primordial Rise still has no
  clip). `tools/make_hall_clips.py` takes `--only` and `--from slug=video`, and
  `tools/make_hall_blurbs.py` has `OVERRIDES` for games whose repository description cannot be read
  or does not say what the game is. The other blurbs were read again from the descriptions.

## [0.6.15] - 2026-12-07

### Changed

- The README's picture of the hall was drawn again from the live registry (54 games), and the walkable
  hall has posters and side art for the games that had none committed. A game with no trailer poster
  takes a picture from its own README; Coastline's screen is cropped below its captions.
- `arcade-hall.sources.json` records a repository that is not public by its owner alone, and a failed
  lookup while writing it leaves the file already there whole.

### Fixed

- A browser that reaches an address with nothing on it (an unknown page on the list's host, a host with
  no game, a game not deployed yet, a missing page of a game) gets a small page that says so and links
  back to every game, instead of a line of JSON or plain text. The statuses are unchanged, and scripts,
  asset loads and `/api/` still get what they did.
- The list page has a tab icon.
- An upload that cannot be written to the data volume is answered 503, not 400, and the server's
  paths are no longer in the body (#99).
- A pre-compressed file asked for by its own name (`game.wasm.gz`) is typed `application/gzip`
  (`.br`: `application/octet-stream`) instead of as what is inside it (#85).
- The hall on a phone held sideways: the help was squeezed to a sliver, the list under "Find a game" to
  nothing, and the "drawing slowly" notice covered the cabinet's card. The help now takes the right of
  the screen, the notice sits between the stick and the play button, and steps aside for the finder.
- The hall's bar no longer wraps "All games" and "Sound off" onto two lines: the filter pill sits under
  the bar up to 900 px. On a 320 px phone the play button and the search placeholder fit.
- The "drawing slowly" notice appears only under about 15 fps (it appeared under 35), and a browser
  capped at 30 fps no longer loses picture quality.
- On a phone the bar over a running game reads "Back" and "Full page", each on one line, with room for
  the game's name; a narrow desktop window no longer pushes Share off the hall's bar.
- Stools stand to one side of their cabinets, so they no longer hide the coin doors.
- The list page on a phone: the search box's hint is no longer cut off, and "Show every game" in an
  empty result reads as a link.
- A tile no longer lists "Other" as a game's engine.
- The folded "Filter and sort" line no longer repeats the search words, which stayed there after the
  box was cleared. A theme, organisation, engine or order chosen after typing keeps the search.
- "Continue playing" includes the game just left when the browser's Back button restores the page.
- Each tile's "Visit its cabinet in the hall" link names its game to screen readers.
- "What's new" no longer shows the leftovers of pictures and tables from a release's notes, or
  GitHub's "New Contributors" list.

## [0.6.14] - 2026-12-01

### Added

- "Find a game" in the hall: the bar's magnifier (or F, /, or Y on a controller) opens a panel with a
  search box, "Continue playing" (the games this browser opened last, the list page's `arcade.recent`)
  and "Surprise me". Picking one takes the visitor straight to that cabinet, facing it, after a short
  fade (none with Reduce motion). The search finds exactly what the list page's search box finds for the
  same words: each cabinet in `layout.json` carries the list's own search text (`search`). On a phone the
  bar's Find and Sound become icons up to 480 px to make room.

### Changed

- The hall on a portrait phone draws a wider view (it keeps at least 66 degrees across, up to a
  100 degree vertical field of view), so walking down an aisle shows the cabinets' screens, not only
  their sides. Landscape screens and the Field of view setting are unchanged.
- The hall's card and play button name only a cabinet the visitor is facing (within about 73 degrees
  of the view), not one beside them and out of sight. A cabinet they chose to walk to (a click, a tap,
  Tab, the map) stays offered unless they turn their back on it or walk off themselves, since the walk
  there never turns the view.
- The hall's help opens by itself on a first visit only (then from "?"), and closes as soon as the
  visitor walks or looks round instead of staying 9 seconds.
- On a phone (up to 480 px) the bar no longer shows a clipped "5.." where it names the spot; the card
  names the cabinet.

## [0.6.13] - 2026-11-24

### Added

- Several featured games, chosen in the registry: an optional `featured: <n>` per game in `games.yaml`
  (a whole number from 1, its place among the featured games; two games may not share one), reported
  by `/api/games` as `featured`. The hall's stage holds every featured game side by side in that order,
  widening for more than three, instead of Roam alone (which was written into `hall.py`). With none
  featured the stage stands empty.

### Changed

- Internal: the server's hosting policy (which game a host names, `/api/games` descriptions, upload and
  rollback, play counting) moved out of `server.py` into `src/arcade/hosting/`, a pure core behind small
  ports (`GameCatalog`, `VersionStore`, `PlayCounter`, `EventReporter`, `ReleaseNotes`) with the
  production adapters wired in `hosting/service.py`. No behaviour changed: every response, status, error
  text and log line is the same (checked old against new over 2,352 generated requests).

## [0.6.12] - 2026-11-20

Documentation only: `/random`, the `/hall` redirect, the walk rate limit's client cap and the upload's
store-failure status were documented (#98, #100).

## [0.6.11] - 2026-11-15

### Added

- `GET /api/games/<slug>/bundle` on the API host: a game's live version as a `.tar`, as it was uploaded
  (less arcade's stamp files and the `.gz` siblings it wrote), so a game can be kept and played offline.
  Public and cross-origin like `/api/games`, and not counted as a play.

## [0.6.10] - 2026-11-09

### Added

- Finding a game on the list page, all of it working without script: a search box (`/?q=cat`, a GET
  form the server answers; with script the list narrows as you type) over title, slug, theme tags and
  engine, which `/api/games` and the hall (`/hall/?q=`) take too; *Random game*, a link to the new
  `GET /random` (a `302` to a deployed game among the chips in force; with script, among the games
  shown); *Most played this week*, up to 5 deployed games over the seven complete UTC days before today
  with the same k = 10 floor as `/api/activity` and no counts shown; and *Continue playing*, the games
  this browser opened last from the list or the hall, kept as slugs in its own `localStorage`
  (`arcade.recent`, every access in a try) and hidden when there are none. The page's one inline script
  is allowed by its hash in the CSP, which now also has `form-action 'self'`. Every control is at least
  44 px tall, and nothing scrolls sideways at 320 px.
- A *New* badge on the list page for a game added in the last 14 days, as the hall's ribbon.
- *What's new*: a deployed game whose current version is a release shows that GitHub release's notes,
  folded, on its tile, and `/api/games` reports them as `notes`. `src/arcade/remote.py` looks them up in
  a background thread, one unauthenticated request per new version (never for a `-SNAPSHOT` build), at
  most 30 an hour and paused for an hour on a 403 or 429, and keeps them under `<data>/.remote/`. A
  request never waits on GitHub, and a failure is silent.
- New cabinets need no manual step: a game with no poster in `hall_assets/posters/` gets its trailer
  still from `https://danielstephenson.dev/trailers/<repo-name>.jpg` once that answers (fetched in the
  background, served at `/hall/fetched/<slug>.jpg`, refreshed weekly); until then its screen is a title
  card with its organisation and tags. A game with no blurb takes the first sentence of its release
  notes, else a line from its tags and engine. `ARCADE_REMOTE=off` turns the lookups off.
- The registry's `added:` also takes a UTC time (`2026-10-02T03:31:15Z`), for dates backfilled from
  the commit that first registered a game.
- `tools/hall_dev_server.py --remote on` looks things up as production does, and names each game's
  placeholder version like its live one.

### Changed

- A play is counted at most once per visitor per game per UTC day: reloads, second tabs and later
  visits the same day no longer add to `plays`, `.plays-daily` or the `page-served` trace event. Whether
  a visitor has played a game today is a keyed hash in memory (HMAC-SHA256 of the client address, the
  last `X-Forwarded-For` hop, with the User-Agent and slug, under a random key replaced with every hash
  at midnight UTC; at most 100,000 a day), never written or reported (`src/arcade/visits.py`). Counts
  already kept are unchanged.
- A User-Agent containing `arcade-watch` (the nightly health check's marker, on every profile, its
  iPhone one included) is never a play.

### Fixed

- The hall's bar no longer runs off a 320 px screen when the "Visible as" pill shows: under 390 px,
  *All games* and *Sound* become their icons (named by `aria-label`), and the line saying where you are
  gives up its letters.
- On a phone, the heart on a cabinet's card can be tapped with the help panel open: the card stays (in
  a shorter form) and the help opens under it, instead of the help hiding the card.

## [0.6.9] - 2026-11-07

### Fixed

- Malformed requests get their documented 4xx instead of a hang or a dropped connection. A negative
  `Content-Length` no longer skips the size cap and waits for the client to hang up: it counts as
  absent (**411** from `PUT .../versions/<version>` and `POST /api/walks`, **400** from
  `POST .../current`). A `Content-Length` that is there but unusable now always closes the connection,
  since the end of the body is unknown. A JSON body nested too deeply to parse (`POST /api/walks`,
  `POST .../current`) and a walk's coordinate too large for a float get a **400**.
- A damaged upload gets a **400** saying so instead of a dropped connection. Only the opening of the
  archive was guarded, and only partly: damage found further in (a bad checksum, a cut-off or corrupt
  compressed stream, an encrypted or unsupported zip member), and some kinds found while opening it or
  the `game.zip` inside it, stopped the handler with no response. Nothing was written in these cases.
- A `game.zip` with one of tak's four assets damaged is refused with a **400** (or a **413** if the
  four unpack past the size cap) instead of going live. Only the zip's list of names was checked, so
  such an upload got a **201** and `GET /tak/<asset>` then dropped the connection for players. A stored
  `game.zip` that cannot be read, as in a version uploaded before this check, now gets `/tak/`'s **404**
  with the isolation headers.

## [0.6.8] - 2026-11-04

Documentation only: the README and the server's docstring were brought back in line with the code (#75).

## [0.6.7] - 2026-11-01

### Added

- Ghosts of recent visitors in the hall (RFC 0030 §2). arcade now also counts plays per UTC day
  (`<slug>/.plays-daily`, dates and counts only, the last 35 days, written atomically beside the
  unchanged all-time `plays`), and `GET /api/activity` publishes only a 0–4 level per game from the
  seven complete UTC days before today, with nothing below k = 10 plays. `hall-ghosts.js` turns the
  levels into a few anonymous figures (at most 12, 6 on a phone or in economy) that come in through
  the door, walk round the cabinets to the busy ones, stand there as if playing and leave, for
  `hall-people.js` to draw; they stand still under reduced motion. Settings has "Show ghosts of recent
  visitors" (on by default).
- Walk replays in the hall (RFC 0030 §3), opt-in. "Share my walk anonymously" in the hall's settings
  (off by default) records a coarse outline of the visit (a point every 0.5 s of walking, rounded to
  0.25 m, at most 60 s, and the cabinets walked up to) and sends it once, when the page is left or a
  game opens. `POST /api/walks` checks it strictly, re-clamps every point to walkable floor (a Python
  port of `hall-walk.js`'s collision, `src/arcade/walks.py`) and keeps it under the UTC day with no
  identifiers: at most 200 a day (a random sample), 7 days. "The hall today" (in the help panel, shown
  only when there are at least 10 walks; `/hall/?replay=today`) plays a sample back as grey figures
  through `HallPeople`, re-anchored to each cabinet by slug when the cabinets have moved since.
  `layout.json` gains `layoutKey`, a hash of the cabinets' order. See the README's privacy notes.
- Filter mode. The registry takes optional `tags:` (theme tags, a flow list, parsed strictly) and
  `engine:` (`strata`, `tak`, `sdl` or `other`; a tak game is always `tak`, a static game defaults to
  `other`), and `/api/games` reports `tags`, `org` (from `repo`) and `engine`. The landing page has
  chips for each tag, organisation and engine and an order (A–Z, most played, newest), all in the
  query string (`/?tag=halloween&engine=strata&sort=plays`) and rendered by the server without script.
  `/halloween` is the Halloween list in the hall season's colours. The hall takes the same query
  (`/hall/?tag=halloween`, with `?at=` too): matching cabinets stay lit and the rest go dark, with
  nothing moved. `/api/games` filters by the same query. `src/arcade/filters.py` holds the matching.
- "Share this spot" in the hall's bar: copies a link to where the visitor stands (with a short note to say
  so), or opens the share sheet on a phone (Web Share API). At a cabinet the link is `/hall/?at=<slug>`,
  elsewhere `/hall/#p=<place>`. On a phone the bar's controls are a little tighter so none wraps.
- The landing page links each deployed game to its cabinet in the hall ("Visit its cabinet in the hall",
  `/hall/?at=<slug>`), under the link to the game itself.
- Link previews for the hall: `/hall/` names a 1200x630 card (`og:image`, `twitter:image`) of the arcade
  floor seen from the door, and `/hall/?at=<slug>` names that game's own card (its cabinet, poster on the
  screen) with its title and blurb. The cards are rendered with Strata by `tools/make_hall_cards.py` from
  the hall's own layout and posters, committed under `src/arcade/hall_assets/cards/`, and served at
  `/hall/cards/<name>.jpg`; a game with no card yet unfurls with the hall's.
- The walkable hall at `https://play.<base>/hall/`: the README's arcade hall, live in the browser on
  Strata's web kit. Walk with WASD/arrows and mouse look, or a stick and tap-to-walk on a phone; walk up
  to a cabinet and press E (or tap) to play. Games open in a frame over the hall with "Back to the hall"
  (`ARCADE_HALL_EMBED=on`; the hall serves itself isolated or not to match each game) or as their own page
  (the default), and the visitor's place is kept. `GET /hall/layout.json` serves the layout, which
  `src/arcade/hall.py` now shares with `tools/make_hall_media.py`. The landing page links to it.
- Pre-compressed files: every compressible file in an upload (`application/wasm`, HTML, JavaScript,
  CSS, plain text, JSON, web manifests, SVG; 1 KiB or more) gets a `<name>.gz` sibling at gzip level
  9, and a bundle's own `<name>.br` / `<name>.gz` are used as shipped. A request is answered from
  the variant its `Accept-Encoding` prefers, with `Content-Encoding`, `Vary: Accept-Encoding` and a
  per-variant `ETag`, so a compressing proxy in front no longer compresses multi-MB `.wasm` on every
  response. Versions stored before this are backfilled lazily, one file at a time in a background
  thread, the first time each file is requested.
- The hall's cabinets are real arcade cabinets (`src/arcade/hall_model.py`, shared by the page and the
  README picture): bevelled side panels with a T-molding edge in the organisation's colour, a sloped
  control deck, a coin door with glowing coin slots, a bevelled bezel and a speaker grille. Each side
  panel carries side art made from the game's poster (`posters/<slug>.side.jpg`, by
  `tools/make_hall_posters.py`). Cabinets further than about 8 m are drawn as simple stand-ins, swapped
  by the engine (`hall_set_lods`), so the economy tier keeps 60 fps on a software renderer.
- The hall's room: a patterned arcade carpet, a suspended ceiling with framed light panels, a neon
  ARCADE sign over the door, stools under some cabinets' decks (with their own colliders) and plush
  prizes on the prize shelves.

### Changed

- The list page puts the games first: Filter and sort is folded into one line (a closed `<details>`)
  that names what is applied ("Halloween, Most played"), with Clear filters beside it, so a filtered
  link such as `/?tag=halloween` opens on the games rather than on rows of chips.
- The Hall of Fame board reads every board's #1 from arcade-social's `GET /v1/boards/top` in one request,
  instead of one request per game and one per board (about 36 per tab every ten minutes). Against an
  arcade-social without that route it falls back to the per-game reads.
- Files are streamed in 64 KiB chunks instead of being read whole into memory for each response.
  Ten parallel downloads of an 18 MB file peaked at 180 MB RSS before and 25 MB after.

### Fixed

- The tick on the chosen filter chip and order showed as stray characters ("¹3 A–Z"): the CSS escape
  `"\2713"` sat in a plain Python string, which read it as an octal escape. It is now escaped for CSS.
- `--help` for `routers`, `hosts` and `check-registry` now describes the registry argument and
  `--domain` (naming its default, `play.danielstephenson.dev`) instead of listing them bare.
- `GET /api/activity` sends one response. It used to send a stray `404 not found` straight after
  the levels, so the next request on the same kept-alive connection got that 404 instead of its
  own answer.

## [0.6.6] - 2026-10-28

### Changed

- The share-preview image, `src/arcade/og.png`, is redrawn as a 3D scene: rows of arcade cabinets
  on a checkered floor at night, each screen glowing a different colour, rendered with
  [Strata](https://github.com/Preponderous-Software/strata), with the title and play domain over
  it. Its alt text now describes the picture. It is drawn from `og-card/card.json` by
  community-site-kit's `tools/og-card` as a 256-colour PNG (61 KB, under the 150 KB the tests
  allow) and is pre-rendered, so nothing 3D runs on the landing page.

## [0.6.5] - 2026-10-24

Tests and documentation only; no behaviour changed (#19 to #25).

## [0.6.4] - 2026-10-17

Documentation only: the README and `examples/games.yaml` now show registry keys, status codes and
settings the source already had (#14).

## [0.6.3] - 2026-10-13

### Fixed

- A registry file that does not exist or cannot be read is reported by `routers`, `hosts`,
  `check-registry` and `serve` as one `arcade: <message>` line on stderr (exit status 1, as before)
  instead of a Python traceback, the same way an invalid registry already was.

## [0.6.2] - 2026-10-06

### Added

- Share-preview metadata on the landing page: `og:type`, `og:site_name`, `og:title`,
  `og:description`, `og:url` (`https://play.<base>/`) and a `twitter:card` with its title and
  description, so a shared link to `play.<base>` unfurls with a title and description.
- A share-preview image: `og:image` and `twitter:image` (`https://play.<base>/og.png`) with
  `og:image:type`, `og:image:width` (1200), `og:image:height` (630) and alt text, and the Twitter
  card is now `summary_large_image`. The image, `src/arcade/og.png`, is a 1200x630 PNG of the
  page's name, description and domain in its dark colours. `GET /og.png` serves it as `image/png` on
  the API host only, never on a game's host, so it cannot shadow a static game's own `/og.png`.
- `GET /robots.txt` on `play.<base>`: `User-agent: *` / `Allow: /` as `text/plain`. Like
  `/version.json`, it is answered on the API host only, never on a game's host, so it cannot shadow
  a static game's own `/robots.txt`.
- Optional `canonical:` registry field: the game's main public page, as an https URL. When it is set,
  every HTML response for the game, on its slug host and on its aliases, carries
  `Link: <url>; rel="canonical"`. Search engines then index one address for the game instead of
  splitting it across `<slug>.play.<base>`, old alias hosts and the portal page that frames it.
  Non-HTML files and games without the field send no Link header.

## [0.6.1] - 2026-10-04

### Added

- `GET /version.json` on `play.<base>`: `{"version": "<arcade.__version__>"}` with
  `Content-Type: application/json` and `Cache-Control: no-store`, so a deploy can be verified by the
  version it reports. It is answered on the API host only, never on a game's host, so it cannot
  shadow a static game's own `/version.json`.

## [0.6.0] - 2026-10-03

### Added

- A landing page at `https://play.<base>/` (and `/index.html`) instead of the 302 to the portal: a
  small static HTML page generated from the registry, listing every game by title and linking it to
  `https://<slug>.play.<base>/` (a game with nothing deployed is listed as "Coming soon", unlinked),
  with a prominent "Browse all games" link to `ARCADE_LANDING_URL`. No script and no external request
  (enforced by its CSP), light and dark, phone-first; `Cache-Control: public, max-age=60`.
- `ARCADE_LANDING_MODE`: `page` (default) or `redirect`, which keeps the old 302 to
  `ARCADE_LANDING_URL`. Any other value refuses to start. The API is unchanged.

## [0.5.0] - 2026-10-02

### Changed

- Game responses send `Cross-Origin-Resource-Policy: cross-origin` (was `same-origin`), so the
  portal can embed a game in an iframe: a cross-origin-isolated parent page may only load a child
  document whose CORP allows it. Measured in Chromium: with `same-origin` the embedded tak game was
  blocked, and with `cross-origin` it booted isolated. COOP/COEP, which give a game its isolation,
  are unchanged, and every file served is public.

### Added

- `ARCADE_TRAEFIK_MIDDLEWARES` (comma-separated, default `secure-headers@file`): the middlewares on
  every generated game router. The gateway uses a framing-allowing set for games.

## [0.4.0] - 2026-10-02

### Added

- Play counts: each time a person loads a game's page (a GET of its index; crawlers, link
  previewers and scripts are excluded by User-Agent), arcade adds one to an atomically written
  counter beside that game's versions. `GET /api/games…` reports it as `plays`. Nothing about the
  visitor is stored.
- `GET /api/games` and `GET /api/games/<slug>` send `Access-Control-Allow-Origin: *`, so the
  portal can show play counts from the browser. Uploads and rollback stay same-origin.
- `plays`, like `current`, can no longer be used as a version name.

## [0.3.1] - 2026-10-02

### Fixed

- A version named `current` is refused. It used to collide with the pointer file and leave that
  game, and `GET /api/games` for every game, failing. An unreadable pointer now reads as "nothing
  deployed" instead of raising.
- A static upload holding a top-level `.uploaded`, or a path that is both a file and a directory,
  gets a 400 instead of a dropped connection. Any storage error is answered as a 400.
- Static ETags hash the file path, so names with quotes or non-Latin-1 characters are served.

## [0.3.0] - 2026-10-01

### Added

- Bundle kinds (RFC 0012): `kind: static` in `games.yaml` serves any uploaded tree with
  `index.html` and `version.txt` at its root as files (pygbag, Emscripten, plain HTML/JS). Uploads
  are validated before anything is written: no links, absolute paths, `..` or empty segments; at
  most 10,000 files.
- `isolation: on|off` per game: off by default for static games, so a build that loads a CDN
  runtime without CORP works; tak games must keep it on. It is decided for each request, never
  carried over a kept-alive connection. Verified with a real pygbag 0.9.3 build served through
  arcade in Chromium.
- `kind` and `isolation` in `GET /api/games…`; `.wasm`/`.mjs`/`.data`/`.apk` content types.

## [0.2.0] - 2026-10-01

### Added

- `GET /traefik/dynamic.json` on the internal hostname (`ARCADE_INTERNAL_HOST`, default `arcade`)
  only: the games' routers as a Traefik HTTP-provider document, without `play.<base>`, which the
  gateway routes with compose labels. A `games.yaml` change becomes routers and certificates
  within one poll. Verified against Traefik v3.5.3, including that Traefik keeps the routers while
  arcade is down.
- `ARCADE_TRAEFIK_SERVICE` (default `arcade@docker`) and `hosts --games-only`.

## [0.1.0] - 2026-10-01

### Added

- The arcade server (RFC 0006 v1.1). It serves `<slug>.play.<base>` and registry aliases with tak's
  exact routes and the three cross-origin isolation headers on every response, and serves `/tak/`
  from each game's own `game.zip`.
- An upload API with a bearer token per game (only its SHA-256 is stored), validation before any
  write, immutable versions, `?activate=false`, rollback via `POST …/current`, pruning to the last 5
  versions (never the current one), and atomic writes.
- A strict, stdlib-only parser for `games.yaml` that reports errors by line and hot-reloads, keeping
  the last good registry on error.
- `python -m arcade routers|hosts|check-registry|hash-token`: generated Traefik routers, one per
  host (TLS option B), with `--check` for CI.
- Optional trace reporting (`page-served` per slug) through the vendored trace-client-python 0.3.0.
- A Dockerfile with a `/healthz` health check, and CI on Python 3.8 and 3.12 plus an image smoke test.
