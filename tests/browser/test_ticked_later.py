"""Two videos ticked in a list for LATER: those two come, though the list got a new one on top meanwhile."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

import pytest
from conftest import signed_in
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


@pytest.fixture
def feed(media_site):
    class Handler(BaseHTTPRequestHandler):
        videos = ["clip", "second", "third"]

        def log_message(self, *args):
            pass

        def do_GET(self):
            body = ('<?xml version="1.0"?><rss version="2.0"><channel><title>Mix</title>' + "".join(
                f'<item><title>Video {v}</title><guid>{v}</guid><enclosure url="{media_site}/{v}.mp4" type="video/mp4"/></item>'
                for v in self.videos) + "</channel></rss>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/rss+xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{server.server_address[1]}/feed.xml"
    yield Handler
    server.shutdown()
    server.server_close()


def test_the_ticked_ones_are_downloaded_later(page, app_url, feed, downloads):
    from mellow import jobs
    page.locator(".url-input").fill(feed.url)
    page.locator(".url-row .btn-primary").click()
    rows = page.locator(".pl-queue-item")
    expect(rows).to_have_count(3, timeout=30_000)
    rows.nth(0).click()                                     # untick the first
    expect(page.locator(".pl-queue-check.on")).to_have_count(2)
    page.locator(".info-actions").get_by_text("LATER").click()
    page.locator(".info-actions .btn-primary, .info-actions .btn-amber").first.click()
    page.get_by_text("JUST DOWNLOAD").click()
    for _ in range(100):
        waiting = [j for j in jobs.manager.status()["jobs"] if j["status"] == "queued"]
        if waiting:
            break
        page.wait_for_timeout(50)
    feed.videos = ["long", *feed.videos]                    # a new video on top, before its hour
    urlopen(Request(f"{app_url}/api/queue/{waiting[0]['id']}/start-now", data=json.dumps({}).encode(),
                    headers={"Content-Type": "application/json", **signed_in()}), timeout=30).close()
    assert jobs.manager.wait_idle(60)
    assert sorted(p.stem for p in downloads.rglob("*.mp4")) == ["Video second", "Video third"]
