"""Where a download's time goes, from the DOWNLOAD click to the finished file (#179, #145).

    python scripts/download_bench.py [--long-secs 600] [--rate 10] [--page-delay 0]
                                     [--runs 1] [--case NAME] [--json out.json]

Makes a little video site on 127.0.0.1 (DASH: video and audio as separate
streams, like YouTube, so every video download merges; a poster picture and an
English subtitle track; each connection throttled to `--rate` MB/s), then runs
the app's own routes in this process (Flask's test client, a signed-in window)
the way the Feed does: POST /api/info (ANALYZE), then POST /api/download, and
waits for the job's terminal event. Nothing is mocked: yt-dlp, ffmpeg, the job
queue, the history database and the SSE push are the real ones, in a temporary
home.

For each case it prints the wall time split into phases (the analysis, the
download's own extraction, the network download, each post-processor, the
history row), what ffmpeg wrote (how many full copies of the file), the bytes
this process wrote, its CPU (and the part spent in our progress callbacks),
the SSE events sent and the queue file saves, and peak memory. Linux only for
the write counters (/proc/self/io, getrusage's ru_oublock); elsewhere they read 0.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MB = 1024 * 1024


# ── The media site ─────────────────────────────────────────────────────────────

def _make_video(folder: Path, name: str, secs: int) -> None:
    """A 720p DASH video (x264 + AAC in separate streams) and its page."""
    out = folder / "dash" / name
    out.mkdir(parents=True)
    subprocess.run([
        "ffmpeg", "-v", "error", "-y",
        "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=25:duration={secs}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}",
        "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "3M", "-pix_fmt", "yuv420p",
        "-g", "50", "-c:a", "aac", "-b:a", "128k", "-shortest", "-map", "0:v", "-map", "1:a",
        "-f", "dash", "-seg_duration", "4", "-use_template", "1", "-use_timeline", "0",
        "-adaptation_sets", "id=0,streams=v id=1,streams=a", str(out / "manifest.mpd"),
    ], check=True)
    cues = "".join(f"\n\n{i}\n00:{i // 60:02d}:{i % 60:02d}.000 --> 00:{i // 60:02d}:{i % 60:02d}.900\nline {i}"
                   for i in range(0, secs, 10))
    (folder / "subs").mkdir(exist_ok=True)
    (folder / "subs" / f"{name}.vtt").write_text("WEBVTT" + cues + "\n", encoding="utf-8")
    (folder / "watch").mkdir(exist_ok=True)
    (folder / "watch" / f"{name}.html").write_text(
        f"<html><head><title>Bench {name}</title></head><body>"
        f'<video poster="/poster.jpg" controls>'
        f'<source src="/dash/{name}/manifest.mpd" type="application/dash+xml">'
        f'<track kind="subtitles" src="/subs/{name}.vtt" srclang="en" label="English">'
        f"</video></body></html>", encoding="utf-8")


def make_site(folder: Path, long_secs: int) -> dict[str, int]:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                    "testsrc2=size=1280x720:rate=1:duration=1", "-frames:v", "1",
                    str(folder / "poster.jpg")], check=True)
    sizes = {"short": 30, "long": long_secs}
    for name, secs in sizes.items():
        _make_video(folder, name, secs)
    return sizes


class _Throttled(SimpleHTTPRequestHandler):
    rate = 10 * MB   # bytes per second, per connection
    page_delay = 0.0  # seconds before a video's page answers

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        if self.path.startswith("/watch/"):
            # What extracting the video costs: YouTube's page, player and its
            # JavaScript challenge take seconds; the local site none
            time.sleep(self.page_delay)
        super().do_GET()

    def copyfile(self, source, outputfile) -> None:
        chunk = 64 * 1024
        t0, sent = time.monotonic(), 0
        while data := source.read(chunk):
            outputfile.write(data)
            sent += len(data)
            ahead = sent / self.rate - (time.monotonic() - t0)
            if ahead > 0:
                time.sleep(ahead)


def serve(folder: Path, rate: float, page_delay: float = 0.0) -> tuple[str, ThreadingHTTPServer]:
    handler = type("Handler", (_Throttled,), {"rate": rate, "page_delay": page_delay})
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=str(folder)))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{httpd.server_port}", httpd


# ── Instrumentation ────────────────────────────────────────────────────────────

class Probe:
    """Times what yt-dlp and the app do, by phase, for the run in progress."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.phases: dict[str, float] = defaultdict(float)
        self.order: list[str] = []
        self.ffmpeg_out: list[tuple[str, int]] = []
        self.events = 0
        self.event_bytes = 0
        self.events_by_status: dict[str, int] = defaultdict(int)
        self.hook_cpu = 0.0
        self.persists = 0
        self.terminal: dict | None = None
        self.done = threading.Event()
        self.stage = "analyze"

    def add(self, name: str, secs: float) -> None:
        key = f"{self.stage}: {name}" if name.startswith("extract") else name
        if key not in self.phases:
            self.order.append(key)
        self.phases[key] += secs


PROBE = Probe()


def _timed(owner, attr: str, name) -> None:
    original = getattr(owner, attr)

    def wrapper(*args, **kwargs):
        label = name(*args) if callable(name) else name
        t0 = time.perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            PROBE.add(label, time.perf_counter() - t0)
    setattr(owner, attr, wrapper)


def instrument() -> None:
    import yt_dlp
    from yt_dlp.extractor.common import InfoExtractor
    from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor

    from mellow import analytics, downloader, jobs
    _timed(InfoExtractor, "extract", "extract (yt-dlp extractor)")
    _timed(yt_dlp.YoutubeDL, "dl", "network download")
    _timed(yt_dlp.YoutubeDL, "_write_thumbnails", "write thumbnail")
    _timed(yt_dlp.YoutubeDL, "_write_subtitles", "write subtitles")
    _timed(yt_dlp.YoutubeDL, "run_pp", lambda ydl, pp, *a: f"pp {type(pp).__name__.lstrip('_')}")
    _timed(analytics, "record_download", "history row")
    _timed(downloader, "_save_thumbnail_sidecar", "sidecar thumbnail")

    real_ffmpeg = FFmpegPostProcessor.real_run_ffmpeg

    def run_ffmpeg(self, input_path_opts, output_path_opts, *args, **kwargs):
        result = real_ffmpeg(self, input_path_opts, output_path_opts, *args, **kwargs)
        for path, _ in output_path_opts:
            try:
                PROBE.ffmpeg_out.append((type(self).__name__.lstrip("_"), os.path.getsize(path)))
            except OSError:
                pass
        return result
    FFmpegPostProcessor.real_run_ffmpeg = run_ffmpeg

    make_hook = downloader._make_progress_hook

    def timed_make_hook(*args, **kwargs):
        hook = make_hook(*args, **kwargs)

        def timed(d):
            t0 = time.thread_time()
            try:
                return hook(d)
            finally:
                PROBE.hook_cpu += time.thread_time() - t0
        return timed
    downloader._make_progress_hook = timed_make_hook

    real_push = jobs.manager._push

    def push(event: dict) -> None:
        PROBE.events += 1
        PROBE.events_by_status[event.get("status") or event.get("type") or "?"] += 1
        PROBE.event_bytes += len(json.dumps(event))   # what the SSE stream sends
        real_push(event)
        if event.get("status") in ("complete", "error", "cancelled"):
            PROBE.terminal = event
            PROBE.done.set()
    jobs.manager._push = push

    persist = jobs.manager._persist

    def counted_persist():
        PROBE.persists += 1
        return persist()
    jobs.manager._persist = counted_persist


def _io_written() -> int:
    try:
        for line in Path("/proc/self/io").read_text().splitlines():
            if line.startswith("write_bytes:"):
                return int(line.split()[1])
    except OSError:
        pass
    return 0


# ── Runs ───────────────────────────────────────────────────────────────────────

CASES: dict[str, tuple[str, dict]] = {
    # name: (video, the Feed's DOWNLOAD body beyond url)
    "short video, defaults": ("short", {}),
    "short video, + subtitles": ("short", {"embed_subs": True}),
    "short audio mp3": ("short", {"mode": "audio"}),
    "long video, defaults": ("long", {}),
    "long video, no extras": ("long", {"embed_thumbnail": False, "embed_metadata": False,
                                       "embed_chapters": False}),
    "long video, + subtitles": ("long", {"embed_subs": True}),
    "long video, clip 2 min": ("long", {"start_time": "1:00", "end_time": "3:00"}),
    "long audio mp3 + normalize": ("long", {"mode": "audio", "normalize_audio": True}),
}


def run_case(client, headers, base: str, video: str, extra: dict, out_dir: Path) -> dict:
    PROBE.reset()
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    url = f"{base}/watch/{video}.html"
    self0, kids0 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    io0 = _io_written()
    t0 = time.perf_counter()
    info = client.post("/api/info", json={"url": url}, headers=headers)
    assert info.status_code == 200, info.get_json()
    t_info = time.perf_counter() - t0
    PROBE.stage = "download"
    body = {"url": url, "mode": "video", "quality": "best", "container": "mp4",
            "audio_format": "mp3", "output_dir": str(out_dir), **extra}
    t1 = time.perf_counter()
    answer = client.post("/api/download", json=body, headers=headers)
    assert answer.status_code == 200, answer.get_json()
    assert PROBE.done.wait(1800), "the download never ended"
    t_dl = time.perf_counter() - t1
    from mellow import jobs
    jobs.manager.wait_idle(60)
    self1, kids1 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    assert PROBE.terminal and PROBE.terminal.get("status") == "complete", PROBE.terminal
    final = Path(PROBE.terminal["file_path"])
    size = final.stat().st_size
    return {
        "analyze_s": t_info,
        "download_s": t_dl,
        "phases": {k: PROBE.phases[k] for k in PROBE.order},
        "file": final.name, "file_mb": size / MB,
        "ffmpeg_writes": PROBE.ffmpeg_out,
        "ffmpeg_copies": sum(s for _, s in PROBE.ffmpeg_out) / size if size else 0,
        "python_written_mb": (_io_written() - io0) / MB,
        "ffmpeg_written_mb": (kids1.ru_oublock - kids0.ru_oublock) * 512 / MB,
        "python_cpu_s": (self1.ru_utime + self1.ru_stime) - (self0.ru_utime + self0.ru_stime),
        "hook_cpu_s": PROBE.hook_cpu,
        "ffmpeg_cpu_s": (kids1.ru_utime + kids1.ru_stime) - (kids0.ru_utime + kids0.ru_stime),
        "events": PROBE.events, "event_kb": PROBE.event_bytes / 1024,
        "events_by_status": dict(PROBE.events_by_status),
        "queue_saves": PROBE.persists,
        "peak_rss_mb": self1.ru_maxrss / 1024,
    }


def _median_run(runs: list[dict]) -> dict:
    return sorted(runs, key=lambda r: r["analyze_s"] + r["download_s"])[len(runs) // 2]


def report(name: str, r: dict) -> None:
    print(f"\n## {name}  ->  {r['file']} ({r['file_mb']:.1f} MB)")
    print(f"  ANALYZE (/api/info)            {r['analyze_s']:7.2f} s")
    print(f"  DOWNLOAD click → file          {r['download_s']:7.2f} s")
    for phase, secs in r["phases"].items():
        print(f"    {phase:<30} {secs:7.2f} s")
    writes = ", ".join(f"{pp} {size / MB:.1f} MB" for pp, size in r["ffmpeg_writes"])
    print(f"  ffmpeg wrote                   {r['ffmpeg_copies']:.2f}× the file  ({writes or 'nothing'})")
    print(f"  bytes written: python {r['python_written_mb']:.1f} MB, ffmpeg {r['ffmpeg_written_mb']:.1f} MB")
    print(f"  CPU: python {r['python_cpu_s']:.2f} s (progress hooks {r['hook_cpu_s']:.3f} s), "
          f"ffmpeg {r['ffmpeg_cpu_s']:.2f} s")
    print(f"  SSE: {r['events']} events, {r['event_kb']:.1f} KB "
          f"({r['events'] / max(r['download_s'], 0.001):.1f}/s)  {r['events_by_status']}")
    print(f"  queue file saves {r['queue_saves']}, peak RSS {r['peak_rss_mb']:.0f} MB")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--long-secs", type=int, default=600, help="length of the long video")
    parser.add_argument("--rate", type=float, default=10, help="MB/s per connection")
    parser.add_argument("--page-delay", type=float, default=0.0,
                        help="seconds a video's page takes to answer (a slow extraction)")
    parser.add_argument("--runs", type=int, default=1, help="runs per case (the median is shown)")
    parser.add_argument("--case", action="append", help="only these cases (substring)")
    parser.add_argument("--json", help="also write the results here")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        print("needs ffmpeg on PATH")
        return 1

    with tempfile.TemporaryDirectory(prefix="mellow-bench-") as tmp:
        tmp = Path(tmp)
        home, site = tmp / "home", tmp / "site"
        home.mkdir()
        site.mkdir()
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
        os.environ.pop("XDG_DATA_HOME", None)
        os.environ.pop("XDG_CACHE_HOME", None)
        t0 = time.perf_counter()
        make_site(site, args.long_secs)
        print(f"media made in {time.perf_counter() - t0:.0f} s")
        base, httpd = serve(site, args.rate * MB, args.page_delay)

        sys.path.insert(0, str(ROOT))
        from mellow import analytics, config, jobs, server, session
        analytics.DB_PATH = home / ".mellow_dlp.duckdb"
        config.CONFIG_PATH = home / ".mellow_dlp.json"
        jobs.QUEUE_PATH = home / ".mellow_dlp_queue.json"
        instrument()
        app = server.init_app()
        sid, token = session.new_session()
        client = app.test_client()
        client.set_cookie(session.COOKIE, sid, domain="localhost")
        headers = {session.HEADER: token}

        results = {}
        for name, (video, extra) in CASES.items():
            if args.case and not any(c in name for c in args.case):
                continue
            with open(os.devnull, "w") as quiet, contextlib.redirect_stdout(quiet):
                # yt-dlp's own progress lines: the report is what matters here
                runs = [run_case(client, headers, base, video, extra, tmp / "out")
                        for _ in range(args.runs)]
            results[name] = _median_run(runs)
            report(name, results[name])
        httpd.shutdown()
        if args.json:
            Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
        total = statistics.fsum(r["analyze_s"] + r["download_s"] for r in results.values())
        print(f"\ntotal {total:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
