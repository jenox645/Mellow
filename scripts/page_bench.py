"""What a big sync costs the page: the window's main thread while the events come (#145).

    MELLOW_CHROMIUM=/path/to/chrome python scripts/page_bench.py
        [--items 1000] [--page queue] [--theme classic] [--runs 1] [--json out.json]

Serves the app (mellow.server, a real HTTP server in this process) and
sync_bench's site (a playlist page of `--items` one-second clips), opens the
app in Chromium on `--page`, links the playlist to a folder and runs SYNC NOW,
as the Vault does. Then it prints, from the time SYNC NOW is sent to the
page's toast for the sync's end:

  SSE        messages the page received (and by status)
  main       the renderer's main thread (Chrome's Performance metrics:
             tasks, script, layout, style)
  long tasks tasks over 50 ms (count, total, longest)
  frames     animation frames drawn, and the longest gap between two

Needs ffmpeg and a built frontend (python build_setup.py --frontend-only).
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import download_bench as bench  # noqa: E402  (the throttled site server)
import sync_bench  # noqa: E402  (the big playlist)

MB = 1024 * 1024

# Counts what the page sees: every SSE message, long tasks, animation frames
PAGE_PROBE = """
(() => {
  const p = window.__bench = { sse: 0, byStatus: {}, long: [], frames: 0, maxGap: 0, last: 0, on: false };
  const Real = window.EventSource;
  window.EventSource = function (...args) {
    const es = new Real(...args);
    es.addEventListener('message', e => {
      if (!p.on) return;
      p.sse += 1;
      try { const s = JSON.parse(e.data).status; p.byStatus[s] = (p.byStatus[s] || 0) + 1; } catch {}
    });
    return es;
  };
  window.EventSource.prototype = Real.prototype;
  new PerformanceObserver(list => {
    if (p.on) for (const e of list.getEntries()) p.long.push(e.duration);
  }).observe({ type: 'longtask', buffered: false });
  const frame = t => {
    if (p.on) {
      p.frames += 1;
      if (p.last) p.maxGap = Math.max(p.maxGap, t - p.last);
      p.last = t;
    }
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
})();
"""

METRICS = ("TaskDuration", "ScriptDuration", "LayoutDuration", "RecalcStyleDuration", "LayoutCount",
           "RecalcStyleCount")


def serve_app():
    from werkzeug.serving import make_server

    from mellow import server, session
    app = server.init_app()
    httpd = make_server("127.0.0.1", 0, app, threaded=True)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    session.start_instance(httpd.server_port, publish=False)
    return f"http://127.0.0.1:{httpd.server_port}", httpd


def metrics(cdp) -> dict[str, float]:
    got = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
    return {k: got.get(k, 0.0) for k in METRICS}


def one_run(pw_browser, app_url: str, site_url: str, folder: Path, page_name: str) -> dict:
    from mellow import jobs, session
    context = pw_browser.new_context(viewport={"width": 1280, "height": 900})
    context.add_init_script(PAGE_PROBE)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{app_url}/launch?t={session.launch_token()}")
    page.locator(".nav-item").first.wait_for()
    page.locator(".nav-item", has_text=page_name.upper()).first.click()
    page.wait_for_timeout(1500)
    cdp = context.new_cdp_session(page)
    cdp.send("Performance.enable")
    before = metrics(cdp)
    page.evaluate("window.__bench.on = true")
    t0 = time.perf_counter()
    page.evaluate("""async ([path, url]) => {
      const headers = { 'Content-Type': 'application/json', 'X-Mellow-Token': sessionStorage.getItem('mellow-token') };
      const post = (u, body) => fetch(u, { method: 'POST', headers, body: JSON.stringify(body) })
        .then(r => r.ok ? r.json() : r.text().then(t => { throw new Error(u + ': ' + t); }));
      await post('/api/vault/playlists', { path, url });
      await post('/api/vault/sync', { path });
    }""", [str(folder), f"{site_url}/big.html"])
    # The sync's end, as the page shows it
    page.locator(".notif").filter(has_text="Sync").first.wait_for(timeout=3_600_000)
    wall = time.perf_counter() - t0
    page.evaluate("window.__bench.on = false")
    after = metrics(cdp)
    probe = page.evaluate("window.__bench")
    jobs.manager.wait_idle(120)
    context.close()
    assert not errors, errors
    long = probe["long"]
    return {
        "wall_s": wall,
        "sse": probe["sse"], "sse_by_status": probe["byStatus"],
        **{k: after[k] - before[k] for k in METRICS},
        "long_tasks": len(long), "long_total_s": sum(long) / 1000, "long_max_ms": max(long, default=0),
        "frames": probe["frames"], "max_frame_gap_ms": probe["maxGap"],
    }


def report(r: dict) -> None:
    busy = r["TaskDuration"] / max(r["wall_s"], 0.001) * 100
    print(f"\n## sync: {r['wall_s']:.1f} s")
    print(f"  SSE: {r['sse']} messages ({r['sse'] / max(r['wall_s'], 0.001):.0f}/s)  {r['sse_by_status']}")
    print(f"  main thread: tasks {r['TaskDuration']:.2f} s ({busy:.0f}% busy), script {r['ScriptDuration']:.2f} s, "
          f"layout {r['LayoutDuration']:.2f} s ({r['LayoutCount']:.0f}), "
          f"style {r['RecalcStyleDuration']:.2f} s ({r['RecalcStyleCount']:.0f})")
    print(f"  long tasks: {r['long_tasks']} ({r['long_total_s']:.2f} s, longest {r['long_max_ms']:.0f} ms)")
    print(f"  frames: {r['frames']} ({r['frames'] / max(r['wall_s'], 0.001):.0f}/s), "
          f"longest gap {r['max_frame_gap_ms']:.0f} ms")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--items", type=int, default=1000, help="items in the synced playlist")
    parser.add_argument("--page", default="queue", help="the page open while it syncs")
    parser.add_argument("--rate", type=float, default=5, help="MB/s per connection")
    parser.add_argument("--runs", type=int, default=1, help="syncs, each into a new folder")
    parser.add_argument("--theme", default="classic", help="the theme the window shows (config ui_theme)")
    parser.add_argument("--json", help="also write the results here")
    args = parser.parse_args()
    if not shutil.which("ffmpeg"):
        print("needs ffmpeg on PATH")
        return 1
    if not (ROOT / "static" / "app.bundle.js").exists():
        print("static/ isn't built: python build_setup.py --frontend-only")
        return 1
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="mellow-page-bench-") as tmp:
        tmp = Path(tmp)
        home, site, out = tmp / "home", tmp / "site", tmp / "out"
        for folder in (home, site, out):
            folder.mkdir()
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
        for var in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            os.environ.pop(var, None)
        sync_bench.make_site(site, args.items, 0, 1)
        site_url, site_httpd = bench.serve(site, args.rate * MB)
        sys.path.insert(0, str(ROOT))
        from mellow import config
        from mellow.version import APP_VERSION
        config.update_config(lambda c: c.update(output_dir=str(out), last_seen_version=APP_VERSION,
                                                update_check_on_launch=False, ui_theme=args.theme))
        app_url, app_httpd = serve_app()
        results = []
        with sync_playwright() as pw:
            pw_browser = pw.chromium.launch(executable_path=os.environ.get("MELLOW_CHROMIUM") or None)
            for n in range(args.runs):
                folder = out / f"Big Mix {n + 1}"
                folder.mkdir()
                with open(os.devnull, "w") as quiet, contextlib.redirect_stderr(quiet):
                    r = one_run(pw_browser, app_url, site_url, folder, args.page)
                results.append(r)
                report(r)
            pw_browser.close()
        app_httpd.shutdown()
        site_httpd.shutdown()
        if args.json:
            Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
