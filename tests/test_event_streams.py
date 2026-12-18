"""The event streams open at once (#144).

The server sends a streamed answer's headers with its first chunk. /api/progress and
/api/v1/events waited for their first event: with nothing downloading, the page's
EventSource stayed connecting until the keep-alive ping, 25 s later, and the App's resync
on open (what catches a job that ended while the stream was down) waited as long.
"""
import threading

from mellow import server

OPEN_WITHIN_SECS = 2


def _first_chunks(resp, n: int) -> list[str]:
    """The stream's first `n` chunks, or what came within OPEN_WITHIN_SECS each"""
    got: list[str] = []
    body = iter(resp.response)

    def read():
        for chunk in body:
            got.append(chunk.decode() if isinstance(chunk, bytes) else chunk)
            if len(got) >= n:
                return

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(OPEN_WITHIN_SECS * n)
    return got


def _check_opens_at_once_then_streams(resp):
    assert resp.status_code == 200 and resp.mimetype == "text/event-stream"
    opened = _first_chunks(resp, 1)
    assert opened == [server.SSE_OPENED], "the stream sent nothing before its first event"
    assert opened[0].startswith(":"), "a comment, which EventSource ignores"
    server._push_progress({"status": "queue_done", "count": 1})
    (event,) = _first_chunks(resp, 1)
    assert event.startswith("data: ") and '"queue_done"' in event
    resp.close()


def test_the_page_stream_opens_before_any_event(client):
    _check_opens_at_once_then_streams(client.get("/api/progress", buffered=False))


def test_the_stream_for_programs_opens_before_any_event(client):
    key = client.post("/api/keys", json={"name": "Script", "scopes": ["events:read"]}).get_json()["key"]
    resp = client.get("/api/v1/events", buffered=False, headers={"Authorization": f"Bearer {key}"})
    _check_opens_at_once_then_streams(resp)
