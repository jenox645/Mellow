"""What a page is told about paused downloads when it connects or another job ends (server._paused_now)."""
import json

import pytest

from mellow import downloader, server


@pytest.fixture
def pages(monkeypatch):
    """A page's and another program's event queue, with nothing running."""
    monkeypatch.setattr(server, "_last_progress", {})
    page, program = server._sse_subscribe(), server._sse_subscribe(external=True)
    yield page, program
    downloader.resume()
    for q in (page, program):
        server._sse_unsubscribe(q)


def _heard(q):
    out = []
    while not q.empty():
        e = q.get_nowait()
        out.append((e["status"], e.get("job_id"), e.get("speed")))
    return out


def _progress(job, **more):
    server._push_progress({"status": "downloading", "job_id": job, "pct": 5, "speed": 900, "eta": 3, **more})


def test_a_job_that_ends_while_others_are_paused_leaves_them_shown(pages):
    page, program = pages
    _progress("a")
    _progress("b")
    downloader.pause()
    _heard(page), _heard(program)
    server._push_progress({"status": "cancelled", "job_id": "a"})
    assert _heard(page) == [("cancelled", "a", None), ("downloading", "b", 0), ("paused", None, None)]
    assert _heard(program) == [("cancelled", "a", None)]   # /api/v1/events: each event once, as before


def test_nothing_is_added_when_nothing_is_paused(pages):
    page, _ = pages
    _progress("a")
    _progress("b")
    _heard(page)
    server._push_progress({"status": "cancelled", "job_id": "a"})
    assert _heard(page) == [("cancelled", "a", None)]
    server._push_progress({"status": "cancelled", "job_id": "b"})
    assert server._last_progress == {}


@pytest.mark.parametrize("paused, says", [(True, ["downloading", "paused"]), (False, ["resumed"])])
def test_a_page_that_connects_hears_how_things_are(client, pages, paused, says):
    _progress("a")
    if paused:
        downloader.pause()
    stream = client.get("/api/progress").response
    try:
        assert next(stream) in (server.SSE_OPENED, server.SSE_OPENED.encode())
        lines = [next(stream) for _ in says]
        got = [json.loads((x.decode() if isinstance(x, bytes) else x)[6:]) for x in lines]
        assert [e["status"] for e in got] == says
    finally:
        stream.close()
