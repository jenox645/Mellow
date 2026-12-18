"""The 2-hour soak (#147, "bully it"): the app open for hours while it downloads.

The real app runs as its own process (main.py --no-window, a throwaway home folder), so
what is measured is the app alone, as a user runs it, not the test's own Playwright client.
Its page is open in Chromium. Round after round, with the page switching pages: a video, an
audio conversion, a playlist through the API, a playlist through the Feed like a user, a slow
download paused, resumed and cancelled, and two downloads at once. Every round deletes its
files. Measured every round: the app's memory, threads, open files and child processes, the
page's JS heap (after a garbage collection), DOM nodes, event listeners, the intervals it
has running and how often its progress stream (re)opened (#144).

What must hold at the end: every job ended in exactly one terminal event, no `.part` or
ffmpeg left behind, and nothing grows with the number of rounds (threads, open files,
listeners, DOM nodes, intervals; memory and heap within a margin of the first rounds), and the
page's progress stream opened once: it never dropped and reconnected.

Slow: by hand only (Linux: it reads /proc). The length is MELLOW_SOAK_SECS (default 7200);
MELLOW_SOAK_LOG names a CSV file to keep the samples in (written after every round).
MELLOW_SOAK_IDLE_SECS leaves the app idle that long after each round, the page open: downloads
every few minutes rather than back to back, so the idle polls and timers run for hours too (#144).

    MELLOW_SOAK_SECS=600 python -m pytest tests/browser/test_soak.py -m slow -s
"""
from __future__ import annotations

import csv
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from mellow import session
from mellow.datadir import data_dir as real_data_dir  # conftest swaps the module's for each test
from mellow.version import APP_VERSION

# Not `browser`: CI's browser job runs `-m browser`, and this takes hours
pytestmark = [pytest.mark.slow,
              pytest.mark.skipif(not sys.platform.startswith("linux"), reason="reads /proc")]

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from smoke_binary import app_env, sign_in  # noqa: E402

SOAK_SECS = float(os.environ.get("MELLOW_SOAK_SECS", 7200))
IDLE_SECS = float(os.environ.get("MELLOW_SOAK_IDLE_SECS", 0))
START_TIMEOUT_SECS = 60
JOB_TIMEOUT_SECS = 120
TERMINAL = {"complete", "error", "cancelled"}
PAGE_KEYS = "123456"

# Counts, in the page, the progress streams opened and the intervals still running (#144)
PAGE_COUNTERS = """
(() => {
  const c = window.__soak = { sseOpens: 0, intervals: new Set() };
  const RealES = window.EventSource;
  window.EventSource = function (...args) {
    const es = new RealES(...args);
    es.addEventListener('open', () => { c.sseOpens += 1; });
    return es;
  };
  window.EventSource.prototype = RealES.prototype;
  const setI = window.setInterval, clearI = window.clearInterval;
  window.setInterval = function (...args) { const id = setI.apply(this, args); c.intervals.add(id); return id; };
  window.clearInterval = function (id) { c.intervals.delete(id); return clearI.call(this, id); };
})();
"""
MEDIA = (".mp4", ".mp3", ".m4a", ".webm", ".mkv")


class App:
    """The app from source, headless, in its own process."""

    def __init__(self, home: Path):
        self.env = app_env(str(home))
        self.proc = subprocess.Popen([sys.executable, str(ROOT / "main.py"), "--no-window"], cwd=ROOT,
                                     env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
        deadline = time.monotonic() + START_TIMEOUT_SECS
        while time.monotonic() < deadline:
            assert self.proc.poll() is None, f"the app exited ({self.proc.returncode})"
            info = session.read_instance(real_data_dir(self.env) / session.INSTANCE_FILE_NAME)
            if info:
                self.info, self.base = info, f"http://127.0.0.1:{info['port']}"
                try:
                    self.headers = sign_in(self.base, info)
                    self("GET", "/api/system")
                    return
                except OSError:
                    pass
            time.sleep(0.2)
        self.stop()
        pytest.fail("the app didn't start")

    def __call__(self, method: str, path: str, body: dict | None = None) -> dict:
        req = Request(self.base + path, method=method, headers={**self.headers, "Content-Type": "application/json"},
                      data=None if method == "GET" else json.dumps(body or {}).encode())
        with urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"null")

    def launch_url(self) -> str:
        token = session.launch_token(self.info["secret"], self.info["port"])
        return f"{self.base}/launch?t={token}"

    def status(self, key: str) -> int:
        for line in Path(f"/proc/{self.proc.pid}/status").read_text(encoding="utf-8").splitlines():
            if line.startswith(key + ":"):
                return int(line.split()[1])
        return 0

    def fds(self) -> int:
        return len(os.listdir(f"/proc/{self.proc.pid}/fd"))

    def children(self) -> list[str]:
        """The app's child processes (ffmpeg left running would show here)"""
        out = []
        for d in Path("/proc").iterdir():
            if not d.name.isdigit():
                continue
            try:
                stat = (d / "stat").read_text(encoding="utf-8")
            except OSError:
                continue
            if stat[stat.rindex(")") + 2:].split()[1] == str(self.proc.pid):
                out.append(f"{d.name}:{stat[stat.index('(') + 1:stat.rindex(')')]}")
        return out

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)


class Terminals:
    """The app's progress stream, read as a page reads it: the terminal events of each job."""

    def __init__(self, app: App):
        self.counts: dict[str, list[str]] = {}
        self.lock = threading.Lock()
        self.resp = urlopen(Request(app.base + "/api/progress", headers=app.headers), timeout=60)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for raw in self.resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                ev = json.loads(line[5:])
                if ev.get("status") in TERMINAL and ev.get("job_id"):
                    with self.lock:
                        self.counts.setdefault(ev["job_id"], []).append(ev["status"])
        except (OSError, ValueError, AttributeError):
            pass   # closed at the end (http.client's reader is gone: AttributeError)

    def jobs(self) -> set[str]:
        with self.lock:
            return set(self.counts)

    def of(self, job_id: str) -> list[str]:
        with self.lock:
            return list(self.counts.get(job_id, []))

    def wait(self, job_id: str, timeout: float = JOB_TIMEOUT_SECS) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if got := self.of(job_id):
                return got[0]
            time.sleep(0.1)
        raise AssertionError(f"job {job_id} sent no terminal event in {timeout} s")

    def close(self):
        self.resp.close()


def _clear(folder: Path) -> None:
    for p in folder.rglob("*"):
        if p.is_file():
            p.unlink()


@pytest.fixture
def app(tmp_path):
    home = tmp_path / "home"
    (home / "Downloads").mkdir(parents=True)
    (home / ".mellow_dlp.json").write_text(json.dumps({
        "output_dir": str(home / "Downloads"),
        "last_seen_version": APP_VERSION,
        "update_check_on_launch": False,
        "auto_sync_enabled": False,
        "keep_awake": False,
        "download_workers": 2,
    }), encoding="utf-8")
    running = App(home)
    running.downloads = home / "Downloads"
    yield running
    running.stop()


def test_two_hour_soak(app, browser, media_site, tmp_path):
    downloads = app.downloads
    terminals = Terminals(app)
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.add_init_script(PAGE_COUNTERS)
    page = context.new_page()
    problems: list[str] = []
    page.on("pageerror", lambda e: problems.append(f"page error: {e}"))
    page.on("console", lambda m: m.type == "error" and problems.append(m.text))
    page.goto(app.launch_url())
    page.locator(".nav-item").first.wait_for()
    cdp = context.new_cdp_session(page)
    cdp.send("Performance.enable")

    def page_metrics() -> dict:
        cdp.send("HeapProfiler.collectGarbage")
        m = {x["name"]: x["value"] for x in cdp.send("Performance.getMetrics")["metrics"]}
        counters = page.evaluate("({sse: __soak.sseOpens, intervals: __soak.intervals.size})")
        return {"heap_mb": m["JSHeapUsedSize"] / 2 ** 20, "nodes": m["Nodes"], "listeners": m["JSEventListeners"],
                "intervals": counters["intervals"], "sse_opens": counters["sse"]}

    def switch_pages():
        page.keyboard.press("Escape")             # a victory overlay or a dialog
        for key in PAGE_KEYS:
            page.keyboard.press(key)
            page.wait_for_timeout(60)
        page.keyboard.press("1")

    def download(body: dict, what: str) -> str:
        job_id = app("POST", "/api/download", body)["job_id"]
        jobs_seen[job_id] = what
        return job_id

    def expect_complete(job_id: str) -> None:
        got = terminals.wait(job_id)
        assert got == "complete", f"{jobs_seen[job_id]}: {got}"

    def active(job_id: str) -> bool:
        return any(j["id"] == job_id and j["status"] == "active" for j in app("GET", "/api/queue/status")["jobs"])

    samples: list[dict] = []
    jobs_seen: dict[str, str] = {}                # job id → what it was
    log = Path(os.environ.get("MELLOW_SOAK_LOG") or tmp_path / "soak.csv")

    def write_log():
        with open(log, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(samples[0]))
            w.writeheader()
            w.writerows(samples)
    t0 = time.monotonic()
    rounds = 0
    try:
        while time.monotonic() - t0 < SOAK_SECS:
            rounds += 1
            # 1. a video, then an audio conversion
            expect_complete(download({"url": f"{media_site}/clip.mp4", "mode": "video"}, "video"))
            expect_complete(download({"url": f"{media_site}/second.mp4", "mode": "audio",
                                      "audio_format": "mp3"}, "audio"))
            switch_pages()

            # 2. a playlist through the API, and every third round one through the Feed like a user
            expect_complete(download({"url": f"{media_site}/playlist", "mode": "video"}, "playlist"))
            if rounds % 3 == 1:
                page.keyboard.press("1")
                box = page.get_by_placeholder(re.compile("youtube", re.I))
                box.fill(f"{media_site}/playlist")
                page.get_by_text("ANALYZE →").click()
                page.locator(".info-actions .btn-primary").wait_for(timeout=30_000)
                before = terminals.jobs()
                page.locator(".info-actions .btn-primary").click()
                page.get_by_text("JUST DOWNLOAD").click()
                deadline = time.monotonic() + JOB_TIMEOUT_SECS
                while not (terminals.jobs() - before) and time.monotonic() < deadline:
                    time.sleep(0.2)
                (fj,) = terminals.jobs() - before
                jobs_seen[fj] = "feed playlist"
                assert terminals.of(fj) == ["complete"], terminals.of(fj)
                page.locator(".victory-overlay").wait_for(timeout=15_000)
                page.locator(".victory-overlay").click()
                box.fill("")

            # 3. a slow download: paused, resumed, cancelled
            j = download({"url": f"{media_site}/slow/long.mp4", "mode": "video"}, "cancelled")
            deadline = time.monotonic() + 30
            while not active(j):
                assert time.monotonic() < deadline, "the slow download never started"
                time.sleep(0.1)
            time.sleep(1.5)
            app("POST", "/api/download/pause")
            time.sleep(1)
            app("POST", "/api/download/resume")
            time.sleep(1)
            app("POST", f"/api/queue/{j}/cancel")
            assert terminals.wait(j, 30) == "cancelled"

            # 4. two at once (download_workers = 2)
            a = download({"url": f"{media_site}/third.mp4", "mode": "video"}, "pair video")
            b = download({"url": f"{media_site}/clip.mp4", "mode": "audio", "audio_format": "m4a",
                          "output_dir": str(downloads / "two")}, "pair audio")
            expect_complete(a)
            expect_complete(b)
            switch_pages()

            status = app("GET", "/api/queue/status")
            assert not status["active"] and not status["queued"], status
            time.sleep(0.5)                   # a cancelled download's files are removed on its way out
            assert not list(downloads.rglob("*.part")), list(downloads.rglob("*.part"))
            assert any(p.suffix in MEDIA for p in downloads.rglob("*")), "nothing was saved this round"
            _clear(downloads)

            sample = {"round": rounds, "secs": round(time.monotonic() - t0),
                      "rss_mb": app.status("VmRSS") / 1024, "threads": app.status("Threads"),
                      "fds": app.fds(), "children": len(app.children()), **page_metrics()}
            samples.append(sample)
            write_log()
            if rounds % 10 == 1:
                print(f"round {rounds} at {sample['secs']} s: {sample}", flush=True)
            if IDLE_SECS:
                page.wait_for_timeout(IDLE_SECS * 1000)   # the page's own timers keep running
    finally:
        terminals.close()
        context.close()
        if samples:
            print(f"{rounds} rounds, {len(jobs_seen)} jobs in {time.monotonic() - t0:.0f} s; samples in {log}")

    # Every job ended once, as it should have
    wrong = {j: (what, terminals.of(j)) for j, what in jobs_seen.items()
             if terminals.of(j) != (["cancelled"] if what == "cancelled" else ["complete"])}
    assert not wrong, wrong
    assert not problems, problems[:10]
    assert not app.children(), app.children()
    assert max(s["children"] for s in samples) == 0, "a process outlived its round"

    # Nothing grows with the rounds: the first rounds (after a warm-up) against the last
    assert rounds >= 10, f"only {rounds} rounds: set MELLOW_SOAK_SECS higher"
    n = max(3, len(samples) // 5)
    first, last = samples[2:2 + n], samples[-n:]

    def med(rows, key):
        return statistics.median(r[key] for r in rows)

    report = {k: (round(med(first, k), 1), round(med(last, k), 1))
              for k in ("rss_mb", "threads", "fds", "heap_mb", "nodes", "listeners", "intervals", "sse_opens")}
    print("first → last (medians):", report)
    assert med(last, "threads") <= med(first, "threads") + 2, report
    assert med(last, "fds") <= med(first, "fds") + 8, report
    assert med(last, "listeners") <= med(first, "listeners") * 1.2 + 50, report
    assert med(last, "nodes") <= med(first, "nodes") * 1.3 + 300, report
    assert med(last, "heap_mb") <= med(first, "heap_mb") * 1.5 + 5, report
    assert med(last, "rss_mb") <= med(first, "rss_mb") + 100, report
    assert max(s["intervals"] for s in samples) <= samples[0]["intervals"] + 2, report
    assert samples[-1]["sse_opens"] == 1, f"the progress stream reopened {samples[-1]['sse_opens'] - 1} times"
