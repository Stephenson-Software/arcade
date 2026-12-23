# @author Daniel McCoy Stephenson
"""One HTTP request and its response (arcade.web)."""

import http.server
import json
import os
import re
from urllib.parse import unquote, urlparse

from arcade import __version__, landing, precompress

ISOLATION_HEADERS = (
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Embedder-Policy", "require-corp"),
    # cross-origin, not same-origin: the portal (another origin) embeds games
    # in an iframe, and a cross-origin-isolated parent may only load a child
    # document whose CORP allows it. Measured in Chromium: with same-origin
    # the embedded tak game is blocked; with cross-origin it boots isolated.
    # Every file here is public, so letting other origins load them costs
    # nothing; COOP and COEP, which give the game its isolation, are unchanged.
    ("Cross-Origin-Resource-Policy", "cross-origin"),
)

_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def byteRange(header, size):
    """The (first, last) byte a Range header asks for, both inclusive; None to
    send the whole file (no header, or one this does not handle: several
    ranges, another unit); "unsatisfiable" when it starts past the end."""
    m = _RANGE.match((header or "").strip())
    if not m or (not m.group(1) and not m.group(2)):
        return None
    if not m.group(1):
        # The last N bytes.
        n = int(m.group(2))
        if n == 0:
            return "unsatisfiable"
        return (max(0, size - n), size - 1) if size else "unsatisfiable"
    start = int(m.group(1))
    if start >= size:
        return "unsatisfiable"
    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
    if end < start:
        return None
    return (start, end)


class Exchange(http.server.BaseHTTPRequestHandler):
    """Reading one request and writing its response: what every area shares.

    A subclass sets `arcade` (arcade.server.Arcade) and says what each verb
    does. The Cross-Origin headers are added here and nowhere else."""

    arcade = None
    server_version = "arcade/" + __version__
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # Per response: a static game with isolation off sends no
    # Cross-Origin headers (RFC 0012); everything else does.
    isolate = True
    # Per response: the game's canonical page, sent as a Link header on
    # HTML so search engines index one address for it, not every host.
    canonical = None

    def startResponse(self):
        """One handler serves a whole keep-alive connection, and a proxy may
        reuse it across hosts: what was set for the last request is undone."""
        self.isolate = True
        self.canonical = None

    # --- the request ----------------------------------------------------

    def host(self):
        host = (self.headers.get("Host") or "").strip().lower()
        if host.startswith("["):
            return host
        return host.split(":", 1)[0].rstrip(".")

    def urlPath(self):
        return unquote(urlparse(self.path).path)

    def query(self):
        return urlparse(self.path).query

    def client(self):
        # Behind Traefik the client is the last address it appended; held
        # only by the walk rate limit and the once-a-day play check,
        # hashed, in memory (arcade.walks, arcade.visits).
        forwarded = [a.strip() for a in (self.headers.get("X-Forwarded-For") or "").split(",") if a.strip()]
        return forwarded[-1] if forwarded else self.client_address[0]

    def contentLength(self):
        """The body's length, or None if there is no usable one. A value
        that is there but unusable leaves the end of the body unknown, so
        the connection cannot carry another request."""
        value = self.headers.get("Content-Length")
        if value is None:
            return None
        try:
            length = int(value)
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            return None
        return length

    def drain(self):
        # Read (and discard) a small body so the connection stays usable;
        # a large one is not worth reading - close instead.
        length = self.contentLength()
        if length is not None and 0 < length <= 1024 * 1024:
            self.rfile.read(length)
        elif length:
            self.close_connection = True

    # --- the response ---------------------------------------------------

    def end_headers(self):
        if self.isolate:
            for name, value in ISOLATION_HEADERS:
                self.send_header(name, value)
        super().end_headers()

    def send(self, status, body=b"", contentType="text/plain; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", contentType)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        if self.canonical and contentType.startswith("text/html"):
            self.send_header("Link", '<%s>; rel="canonical"' % self.canonical)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def text(self, status, message):
        self.send(status, (message + "\n").encode("utf-8"))

    def notFound(self, message, heading="Page not found", plain=None):
        """A 404 a person may be looking at: a page with a way back when
        the request is a browser's (it accepts HTML), otherwise the plain
        line (or `plain`, a JSON body) that scripts and asset loads get."""
        if "text/html" in (self.headers.get("Accept") or ""):
            home = (
                "/" if self.host() == self.arcade.config.domain else "https://%s/" % self.arcade.config.domain
            )
            self.send(
                404,
                landing.errorPage(heading, message, home),
                "text/html; charset=utf-8",
                headers=(
                    ("Content-Security-Policy", landing.ERROR_CSP),
                    ("X-Content-Type-Options", "nosniff"),
                    ("Cache-Control", "no-cache"),
                    ("Vary", "Accept"),
                ),
            )
        elif plain is not None:
            self.json(404, plain)
        else:
            self.text(404, message)

    def json(self, status, payload, public=False, cache=None):
        body = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
        # Public reads (the game list, with play counts) may be fetched by
        # the portal from another origin; writes never are.
        headers = (("Access-Control-Allow-Origin", "*"),) if public else ()
        if cache:
            headers += (("Cache-Control", cache),)
        self.send(status, body, "application/json", headers)

    def cached(self, data, contentType, etag):
        # The URLs are not versioned, so every response is revalidated;
        # the ETag makes an unchanged file a 304 instead of a download.
        headers = (("ETag", etag), ("Cache-Control", "no-cache"))
        if self.headers.get("If-None-Match") == etag:
            self.notModified(headers)
            return
        self.send(200, data, contentType, headers)

    def notModified(self, headers):
        self.send_response(304)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def stream(self, path, contentType, etag, extra=(), backfill=True, ranges=False, cache="no-cache"):
        """Send a stored file - or its .br/.gz sibling, if the client
        accepts it - in chunks, never read whole. False if it is missing
        (a 404 has been sent). With `ranges`, an uncompressed file also
        answers a single byte range (Safari plays a video only from a
        server that does: the hall's trailer clips)."""
        canCompress = precompress.compressible(contentType)
        # The hall's files ship in the image, read-only: their .gz copies
        # are made by hall3d/build.sh, never at run time.
        if backfill and canCompress and precompress.needsGzip(path, contentType):
            self.arcade.backfill.request(path)
        chosen, encoding = precompress.choose(path, self.headers.get("Accept-Encoding"))
        try:
            served = open(chosen, "rb")
        except OSError:
            if encoding is None:
                self.text(404, "Not found")
                return False
            # The variant vanished between the check and the open.
            chosen, encoding = path, None
            try:
                served = open(chosen, "rb")
            except OSError:
                self.text(404, "Not found")
                return False
        with served:
            size = os.fstat(served.fileno()).st_size
            headers = []
            if encoding is not None:
                # Each variant is its own representation, so its own tag.
                etag = etag[:-1] + ("-br" if encoding == "br" else "-gz") + '"'
                headers.append(("Content-Encoding", encoding))
            if canCompress or encoding is not None or self._hasVariant(path):
                headers.append(("Vary", "Accept-Encoding"))
            headers += [("ETag", etag), ("Cache-Control", cache)]
            headers += list(extra)
            if self.headers.get("If-None-Match") == etag:
                self.notModified(headers)
                return True
            span = None
            if ranges and encoding is None:
                headers.append(("Accept-Ranges", "bytes"))
                span = byteRange(self.headers.get("Range"), size)
                if span == "unsatisfiable":
                    self.send_response(416)
                    self.send_header("Content-Range", "bytes */%d" % size)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return True
            if span:
                start, end = span
                served.seek(start)
                self.send_response(206)
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
                size = end - start + 1
            else:
                self.send_response(200)
            self.send_header("Content-Type", contentType)
            self.send_header("Content-Length", str(size))
            for name, value in headers:
                self.send_header(name, value)
            if self.canonical and contentType.startswith("text/html"):
                self.send_header("Link", '<%s>; rel="canonical"' % self.canonical)
            self.end_headers()
            if self.command != "HEAD":
                left = size
                while left > 0:
                    chunk = served.read(min(precompress.CHUNK_BYTES, left))
                    if not chunk:
                        break
                    left -= len(chunk)
                    self.wfile.write(chunk)
        return True

    @staticmethod
    def _hasVariant(path):
        return any(os.path.isfile(path + suffix) for _, suffix in precompress.ENCODINGS)

    def log_message(self, *args):
        pass  # the API logs what matters itself; game traffic is not logged
