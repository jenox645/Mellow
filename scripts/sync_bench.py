"""What the app costs beside yt-dlp in a big sync and in parallel downloads (#145).

    python scripts/sync_bench.py [--items 1000] [--parallel 3] [--long-secs 120]
                                 [--rate 5] [--case NAME] [--json out.json]

Makes a little site on 127.0.0.1 (download_bench's throttled server): a
playlist page of `--items` tiny clips, each at its own link, and `--parallel`
long DASH videos. Then runs the app's own routes in this process (Flask's test
client, a signed-in window), as the Vault and the Feed do:

  sync N items     link the playlist to a folder (POST /api/vault/playlists),
                   SYNC NOW (POST /api/vault/sync), wait for the job's end
  sync, up to date the same again: every item is in the folder's archive
  P downloads      P long videos queued at once with download_workers = P

and prints what the app did around yt-dlp: its CPU, the time in our progress
hooks, the SSE events (count, bytes, per second), the queue file saves, the
history rows and sync reports written (and their time), what the log, the
database and the queue file grew by, and the memory (RSS sampled every 0.2 s:
start, peak, end). Linux for the RSS and write counters.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import download_bench as bench  # noqa: E402  (its site, server and instruments)

MB = 1024 * 1024


def make_site(folder: Path, items: int, parallel: int, long_secs: int) -> None:
    clip = folder / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc=size=160x120:rate=10:duration=1", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "32k", "-shortest", str(clip)],
                   check=True)
    (folder / "n").mkdir()
    for i in range(1, items + 1):
        os.link(clip, folder / "n" / f"{i:05d}.mp4")
    (folder / "big.html").write_text(
        f"<html><head><title>Big Mix {items}</title></head><body>"
        + "".join(f'<video src="/n/{i:05d}.mp4"></video>' for i in range(1, items + 1))
        + "</body></html>", encoding="utf-8")
    for p in range(parallel):
        bench._make_video(folder, f"long{p}", long_secs)


class Watch:
    """RSS every 0.2 s, and what the app's own steps cost."""

    def __init__(self) -> None:
        self.rss: list[int] = []
        self.history_rows = 0
        self.history_s = 0.0
        self.reports = 0
        self.report_s = 0.0
        self._stop = threading.Event()

    def start(self) -> None:
        self.rss = [_rss()]
        self._stop.clear()
        self._thread = threading.Thread(target=self._sample, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join()
        self.rss.append(_rss())

    def _sample(self) -> None:
        while not self._stop.wait(0.2):
            self.rss.append(_rss())


WATCH = Watch()


def _rss() -> int:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except OSError:
        pass
    return 0


def instrument() -> None:
    from mellow import analytics
    bench.instrument()

    def counted(name: str, count: str, secs: str):
        real = getattr(analytics, name)

        def wrapper(*args, **kwargs):
            t0 = time.perf_counter()
            try:
                return real(*args, **kwargs)
            finally:
                setattr(WATCH, count, getattr(WATCH, count) + 1)
                setattr(WATCH, secs, getattr(WATCH, secs) + time.perf_counter() - t0)
        setattr(analytics, name, wrapper)
    counted("record_download", "history_rows", "history_s")
    counted("record_sync_report", "reports", "report_s")


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _files_size(home: Path) -> dict[str, int]:
    return {
        "log": sum(_size(p) for p in home.glob(".mellow_dlp.log*")),
        "db": _size(home / ".mellow_dlp.duckdb") + _size(home / ".mellow_dlp.duckdb.wal"),
    }


def run(home: Path, start, ends: int) -> dict:
    """Run `start()` (which queues jobs) and wait for `ends` terminal events."""
    from mellow import jobs
    bench.PROBE.reset()
    terminals: list[dict] = []
    real_push = jobs.manager._push

    def push(event: dict) -> None:
        real_push(event)
        if event.get("status") in ("complete", "error", "cancelled"):
            terminals.append(event)
    jobs.manager._push = push
    WATCH.history_rows = WATCH.reports = 0
    WATCH.history_s = WATCH.report_s = 0.0
    files0 = _files_size(home)
    self0 = resource.getrusage(resource.RUSAGE_SELF)
    io0 = bench._io_written()
    WATCH.start()
    t0 = time.perf_counter()
    try:
        start()
        while len(terminals) < ends:
            time.sleep(0.05)
            assert time.perf_counter() - t0 < 3600, "the jobs never ended"
        jobs.manager.wait_idle(120)
    finally:
        wall = time.perf_counter() - t0
        WATCH.stop()
        jobs.manager._push = real_push
    self1 = resource.getrusage(resource.RUSAGE_SELF)
    files1 = _files_size(home)
    bad = [t for t in terminals if t.get("status") != "complete"]
    assert not bad, bad
    return {
        "wall_s": wall,
        "python_cpu_s": (self1.ru_utime + self1.ru_stime) - (self0.ru_utime + self0.ru_stime),
        "hook_cpu_s": bench.PROBE.hook_cpu,
        "events": bench.PROBE.events, "event_kb": bench.PROBE.event_bytes / 1024,
        "events_by_status": dict(bench.PROBE.events_by_status),
        "queue_saves": bench.PROBE.persists,
        "history_rows": WATCH.history_rows, "history_s": WATCH.history_s,
        "sync_reports": WATCH.reports, "report_s": WATCH.report_s,
        "log_kb": (files1["log"] - files0["log"]) / 1024,
        "db_kb": (files1["db"] - files0["db"]) / 1024,
        "python_written_mb": (bench._io_written() - io0) / MB,
        "rss_start_mb": WATCH.rss[0] / MB, "rss_peak_mb": max(WATCH.rss) / MB,
        "rss_end_mb": WATCH.rss[-1] / MB,
    }


def report(name: str, r: dict) -> None:
    print(f"\n## {name}: {r['wall_s']:.1f} s")
    print(f"  CPU: python {r['python_cpu_s']:.2f} s (progress hooks {r['hook_cpu_s']:.3f} s)")
    print(f"  SSE: {r['events']} events, {r['event_kb']:.1f} KB "
          f"({r['events'] / max(r['wall_s'], 0.001):.1f}/s)  {r['events_by_status']}")
    print(f"  queue file saves {r['queue_saves']}; history rows {r['history_rows']} "
          f"({r['history_s']:.2f} s); sync reports {r['sync_reports']} ({r['report_s']:.2f} s)")
    print(f"  grew: log {r['log_kb']:.0f} KB, database {r['db_kb']:.0f} KB; "
          f"python wrote {r['python_written_mb']:.1f} MB")
    print(f"  RSS: {r['rss_start_mb']:.0f} MB at start, {r['rss_peak_mb']:.0f} MB peak, "
          f"{r['rss_end_mb']:.0f} MB at the end")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--items", type=int, default=1000, help="items in the synced playlist")
    parser.add_argument("--parallel", type=int, default=3, help="downloads at once")
    parser.add_argument("--long-secs", type=int, default=120, help="length of each parallel video")
    parser.add_argument("--rate", type=float, default=5, help="MB/s per connection")
    parser.add_argument("--case", action="append", help="only these cases (substring)")
    parser.add_argument("--json", help="also write the results here")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        print("needs ffmpeg on PATH")
        return 1

    with tempfile.TemporaryDirectory(prefix="mellow-sync-bench-") as tmp:
        tmp = Path(tmp)
        home, site, out = tmp / "home", tmp / "site", tmp / "out"
        for folder in (home, site, out):
            folder.mkdir()
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
        os.environ.pop("XDG_DATA_HOME", None)
        os.environ.pop("XDG_CACHE_HOME", None)
        t0 = time.perf_counter()
        make_site(site, args.items, args.parallel, args.long_secs)
        print(f"media made in {time.perf_counter() - t0:.0f} s")
        base, httpd = bench.serve(site, args.rate * MB)

        sys.path.insert(0, str(ROOT))
        import logging

        from mellow import applog, config, server, session  # paths under the new HOME
        applog.setup()   # the packaged app's log file, as it is written there
        for handler in list(logging.getLogger().handlers):
            if type(handler) is logging.StreamHandler:
                logging.getLogger().removeHandler(handler)   # the console: this report is the output
        instrument()
        app = server.init_app()
        sid, token = session.new_session()
        client = app.test_client()
        client.set_cookie(session.COOKIE, sid, domain="localhost")
        headers = {session.HEADER: token}
        config.update_config(lambda cfg: cfg.update({"download_workers": args.parallel,
                                                     "output_dir": str(out)}))

        folder = out / "Big Mix"
        folder.mkdir()

        def link_and_sync() -> None:
            answer = client.post("/api/vault/playlists", headers=headers,
                                 json={"path": str(folder), "url": f"{base}/big.html"})
            assert answer.status_code == 200, answer.get_json()
            answer = client.post("/api/vault/sync", headers=headers, json={"path": str(folder)})
            assert answer.status_code == 200, answer.get_json()

        def parallel() -> None:
            for p in range(args.parallel):
                answer = client.post("/api/download", headers=headers, json={
                    "url": f"{base}/watch/long{p}.html", "mode": "video", "quality": "best",
                    "container": "mp4", "output_dir": str(out / "parallel")})
                assert answer.status_code == 200, answer.get_json()

        cases = {
            f"sync {args.items} items": (link_and_sync, 1),
            "sync, up to date": (link_and_sync, 1),
            f"{args.parallel} downloads at once": (parallel, args.parallel),
        }
        results = {}
        for name, (start, ends) in cases.items():
            if args.case and not any(c in name for c in args.case):
                continue
            with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet), \
                    contextlib.redirect_stderr(quiet):
                results[name] = run(home, start, ends)
            report(name, results[name])
        httpd.shutdown()
        if args.json:
            Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
