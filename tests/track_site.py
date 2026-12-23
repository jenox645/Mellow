"""A made-up site whose playlists link to their tracks' own pages, as SoundCloud's or YouTube's do: one track
is refused (HTTP 403), one is gone (404), one breaks off. yt-dlp gets two extractors for it."""
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yt_dlp
from yt_dlp.extractor.common import InfoExtractor


class TrackIE(InfoExtractor):
    _VALID_URL = r"http://127\.0\.0\.1:\d+/track/(?P<id>\w+)"
    _RETURN_TYPE = "video"

    def _real_extract(self, url):
        vid = self._match_id(url)
        self._download_webpage(url, vid)
        return {"id": vid, "title": f"Song {vid}", "url": url.replace("/track/", "/media/") + ".mp4"}


class SetIE(InfoExtractor):
    """A site's playlist: links to the tracks' own pages (a SoundCloud set, a YouTube playlist)."""
    _VALID_URL = r"(?P<base>http://127\.0\.0\.1:\d+)/(?P<kind>set|untitled|channel)/(?P<id>\w+)"
    _RETURN_TYPE = "playlist"

    def _real_extract(self, url):
        base, kind, name = self._match_valid_url(url).group("base", "kind", "id")
        if kind == "channel":       # its entries are lists themselves
            links = [self.url_result(f"{base}/set/gone", SetIE, "gone", "Old uploads"),
                     self.url_result(f"{base}/set/{name}", SetIE, name, "Uploads")]
        else:
            if name == "gone":
                self._download_webpage(f"{base}/track/gone", name)
            links = [self.url_result(f"{base}/track/{i}", TrackIE, i, None if kind == "untitled" else f"Listed {i}")
                     for i in ("ok1", "refused", "gone", "cut", "ok2")]
        return self.playlist_result(links, name, f"The {name} set")


class Site(BaseHTTPRequestHandler):
    refused = {"refused.mp4"}     # the media files answered with a 403
    broken = {"cut.mp4"}          # the ones that break off
    media = b"\0" * 4000

    def log_message(self, *args):
        pass

    def do_GET(self):
        name, kind, body, code, length = self.path.rsplit("/", 1)[-1], "text/html", b"<html></html>", 200, None
        if self.path == "/feed.xml":
            kind = "application/rss+xml"
            body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Pod</title>' + "".join(
                f'<item><title>Episode {i}</title><guid>ep-{i}</guid><enclosure url="http://{self.headers["Host"]}'
                f'/media/{i}.mp4" type="video/mp4"/></item>' for i in ("ok1", "refused")) + "</channel></rss>").encode()
        elif name == "gone":
            code = 404
        elif self.path.startswith("/media/"):
            kind, body = "video/mp4", self.media
            code = 403 if name in self.refused else 200
            length = 2 * len(body) if name in self.broken else None
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(length or len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)
    do_HEAD = do_GET        # noqa: N815


@contextmanager
def serving():
    from yt_dlp.globals import extractors
    yt_dlp.extractor.gen_extractor_classes()                # loads them
    before, extractors.value = extractors.value, {"TrackIE": TrackIE, "SetIE": SetIE, **extractors.value}
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        extractors.value = before
        server.shutdown()
        server.server_close()
