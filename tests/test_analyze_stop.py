"""STOP on an analysis stops the server's extraction too (#147).

Before, STOP (or an edited link, or a newer analysis) only made the page ignore
the answer: yt-dlp went on reading the link for nobody (a big playlist is one
request per page of 100 items). The page names each analysis (`analysis_id`) and
/api/analyze/cancel stops it at its next request.

The site here is a chain of pages, each a meta refresh to the next one, which
yt-dlp's generic extractor follows: one request per hop, like a long playlist."""
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HOPS = 200
HOP_SECS = 0.05


@pytest.fixture
def chain_site():
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server's name)
            hits.append(self.path)
            time.sleep(HOP_SECS)
            n = int(self.path.rsplit("/", 1)[-1] or 0)
            if n < HOPS:
                body = (f'<html><head><meta http-equiv="refresh" content="0; url=/hop/{n + 1}">'
                        f'<title>hop {n}</title></head><body></body></html>')
            else:
                body = '<html><head><title>end</title></head><body><video src="/end.mp4"></video></body></html>'
            data = body.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_HEAD = do_GET  # noqa: N815

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/hop/0", hits
    server.shutdown()
    server.server_close()


def _wait(cond, secs: float = 20) -> None:
    end = time.monotonic() + secs
    while not cond():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.02)


def test_cancel_stops_an_analysis_in_flight(client, chain_site):
    url, hits = chain_site
    answer = {}

    def analyze():
        r = client.post("/api/info", json={"url": url, "analysis_id": "run-1"})
        answer.update(status=r.status_code, body=r.get_json(), at=time.monotonic())

    t = threading.Thread(target=analyze)
    t.start()
    _wait(lambda: len(hits) >= 3)
    r = client.post("/api/analyze/cancel", json={"analysis_id": "run-1"})
    assert r.status_code == 200 and r.get_json() == {"ok": True}
    stopped_at, seen = time.monotonic(), len(hits)
    t.join(10)
    assert not t.is_alive(), "the analysis went on after its cancel"
    assert answer["status"] == 409
    assert answer["body"]["stopped"] is True
    assert answer["at"] - stopped_at < 2
    # At most the request already on its way when the cancel came
    time.sleep(10 * HOP_SECS)
    assert len(hits) <= seen + 1, f"{len(hits) - seen} more requests after the cancel"
    assert len(hits) < HOPS


def test_a_cancel_that_arrives_first_stops_the_analysis_at_once(client, chain_site):
    """STOP sent right after ANALYZE can reach the server before the analysis does."""
    url, hits = chain_site
    assert client.post("/api/analyze/cancel", json={"analysis_id": "run-2"}).get_json() == {"ok": True}
    r = client.post("/api/info", json={"url": url, "analysis_id": "run-2"})
    assert r.status_code == 409 and r.get_json()["stopped"] is True
    assert hits == []
    # So does the playlist read and a search of that run
    r = client.post("/api/playlist-items", json={"url": url, "analysis_id": "run-2"})
    assert r.status_code == 409 and r.get_json()["stopped"] is True
    r = client.post("/api/search", json={"query": "cats", "analysis_id": "run-2"})
    assert r.status_code == 409 and r.get_json()["stopped"] is True
    assert hits == []


def test_other_analyses_are_not_stopped(client, chain_site, monkeypatch):
    """A cancel names one analysis: another one, or one without a name, runs to its end."""
    monkeypatch.setattr(sys.modules[__name__], "HOPS", 4)
    url, hits = chain_site
    client.post("/api/analyze/cancel", json={"analysis_id": "someone-else"})
    for body in ({"url": url, "analysis_id": "run-3"}, {"url": url}):
        hits.clear()
        r = client.post("/api/info", json=body)
        assert r.status_code == 200, r.get_json()
        assert r.get_json()["is_playlist"] is False
        assert len(hits) >= 5


@pytest.mark.parametrize("body", [{}, {"analysis_id": ""}, {"analysis_id": 5}, {"analysis_id": "x" * 1000}])
def test_cancel_takes_only_a_sensible_name(client, body):
    assert client.post("/api/analyze/cancel", json=body).status_code == 400


def test_a_long_name_is_not_an_analysis_name():
    """A name too long for the cancel route is ignored: the analysis runs, unstoppable."""
    from mellow import downloader
    with downloader.analyses.run("x" * 1000) as stop:
        assert stop is None


def test_cancelled_names_are_bounded():
    from mellow import downloader
    from mellow.constants import ANALYSIS_CANCELLED_KEEP
    a = downloader.Analyses()
    for i in range(ANALYSIS_CANCELLED_KEEP * 3):
        a.cancel(f"gone-{i}")
    assert len(a._cancelled) == ANALYSIS_CANCELLED_KEEP
    with a.run("gone-0") as stop:
        assert not stop.is_set()   # forgotten long ago
    with a.run(f"gone-{ANALYSIS_CANCELLED_KEEP * 3 - 1}") as stop:
        assert stop.is_set()
    assert a._running == {}
