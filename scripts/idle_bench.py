"""What the window does when nobody uses it, and which animations restyle it every frame (#144).

    MELLOW_CHROMIUM=/path/to/chrome python scripts/idle_bench.py
        [--themes classic,tactical] [--pages feed,queue,vault,analytics,signal,config]
        [--secs 30] [--downloading] [--json out.json]

Serves the app (mellow.server in this process, as page_bench.py does), opens it in Chromium
and, for each theme and page, measures `--secs` of the window left alone:

  requests   the API calls the page made, by path
  wake-ups   timer, interval and animation-frame callbacks the page ran
  main       the renderer's main thread (tasks, script, style recalcs, layouts)
  animations the CSS animations and transitions running, and the style recalcs per second each
             one causes on its own: every other one paused (by name; a transition by the property
             it animates), against all of them paused. A composited one
             (transform/opacity on an HTML element) costs the main thread nothing; one that
             isn't restyles the page at every frame

then the same with the page hidden (`document.visibilityState`, as a minimised window or a
window behind others is: Chrome also throttles its timers then, which this doesn't).

With --downloading a slow download runs the whole time (a 4-minute clip at 200 kB/s), so
what is measured is the window while something downloads, its progress messages included.

Needs a built frontend (python build_setup.py --frontend-only); --downloading needs ffmpeg.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))
import download_bench as bench  # noqa: E402  (the throttled site server)
from page_bench import serve_app  # noqa: E402

PAGES = ("feed", "queue", "vault", "analytics", "signal", "config")
METRICS = ("TaskDuration", "ScriptDuration", "RecalcStyleDuration", "RecalcStyleCount", "LayoutCount")

# Counts the page's wake-ups and API calls, and can hide the page
PAGE_PROBE = """
(() => {
  const p = window.__idle = { on: false, timeouts: 0, intervals: 0, frames: 0, api: {} };
  const wrap = (name, key) => {
    const real = window[name];
    window[name] = function (fn, ...rest) {
      if (typeof fn !== 'function') return real.call(this, fn, ...rest);
      return real.call(this, function (...a) { if (p.on) p[key] += 1; return fn.apply(this, a); }, ...rest);
    };
  };
  wrap('setTimeout', 'timeouts');
  wrap('setInterval', 'intervals');
  wrap('requestAnimationFrame', 'frames');
  const realFetch = window.fetch;
  window.fetch = function (input, ...rest) {
    if (p.on) {
      const u = new URL(typeof input === 'string' ? input : input.url, location.href).pathname;
      p.api[u] = (p.api[u] || 0) + 1;
    }
    return realFetch.call(this, input, ...rest);
  };
  window.__setHidden = hidden => {
    for (const [prop, value] of [['visibilityState', hidden ? 'hidden' : 'visible'], ['hidden', hidden]]) {
      Object.defineProperty(document, prop, { configurable: true, get: () => value });
    }
    document.dispatchEvent(new Event('visibilitychange'));
  };
  // A CSS animation by its name, a CSS transition as transition:<property>
  const nameOf = a => a.animationName || (a.transitionProperty ? 'transition:' + a.transitionProperty : '');
  // The running CSS animations and transitions, by name: where each runs and what it animates
  window.__animations = (out = {}) => {
    const now = {};
    for (const a of document.getAnimations()) {
      const name = nameOf(a);
      if (a.playState !== 'running' || !name) continue;
      const t = a.effect && a.effect.target;
      const el = t && (t.nodeType === 1 ? t : t.parentElement);
      const where = el ? (el.tagName.toLowerCase() + (el.classList.length ? '.' + [...el.classList].join('.') : ''))
        + (a.effect.pseudoElement || '') : '?';
      const props = new Set();
      try { for (const k of a.effect.getKeyframes()) for (const p of Object.keys(k)) {
        if (!['offset', 'computedOffset', 'easing', 'composite'].includes(p)) props.add(p);
      } } catch {}
      const o = out[name] || (out[name] = { count: 0, where: [], props: [] });
      now[name] = (now[name] || 0) + 1;
      o.count = Math.max(o.count, now[name]);   // the most running at once
      if (!o.where.includes(where) && o.where.length < 3) o.where.push(where);
      for (const p of props) if (!o.props.includes(p)) o.props.push(p);
      o.svg = o.svg || (el && el instanceof SVGElement);
      o.infinite = o.infinite || a.effect.getTiming().iterations === Infinity;
    }
    return out;
  };
  // Pause every running animation of these names, and those that start later (new elements, a
  // transition started again): from their start events, not by polling getAnimations(), which
  // restyles the page itself. A paused transition holds its element where it was
  let paused = [], names = null;
  const pause = a => {
    const name = nameOf(a);
    if (names && a.playState === 'running' && name && (names === '*' || (names.except ? name !== names.except
      : names.includes(name)))) {
      a.pause(); paused.push(a);
    }
  };
  for (const type of ['animationstart', 'transitionrun']) {
    document.addEventListener(type, e => {
      if (!names) return;
      const t = e.target;
      for (const a of (t.getAnimations ? t.getAnimations() : [])) pause(a);
    }, true);
  }
  window.__pause = which => {
    for (const a of paused) { try { a.play(); } catch {} }
    paused = [];
    names = which;
    if (which) for (const a of document.getAnimations()) pause(a);
  };
})();
"""


def metrics(cdp) -> dict[str, float]:
    got = {m["name"]: m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
    return {k: got.get(k, 0.0) for k in METRICS}


def window(page, cdp, secs: float) -> dict:
    """`secs` of the page left alone"""
    page.evaluate("Object.assign(window.__idle, {on: false, timeouts: 0, intervals: 0, frames: 0, api: {}})")
    before = metrics(cdp)
    page.evaluate("window.__idle.on = true")
    t0 = time.perf_counter()
    page.wait_for_timeout(secs * 1000)
    probe = page.evaluate("(() => { window.__idle.on = false; return window.__idle; })()")
    wall = time.perf_counter() - t0
    after = metrics(cdp)
    d = {k: after[k] - before[k] for k in METRICS}
    return {
        "secs": wall,
        "busy_pct": d["TaskDuration"] / wall * 100,
        "script_ms_per_s": d["ScriptDuration"] / wall * 1000,
        "style_per_s": d["RecalcStyleCount"] / wall,
        "style_ms_per_s": d["RecalcStyleDuration"] / wall * 1000,
        "layouts_per_s": d["LayoutCount"] / wall,
        "wakeups_per_min": (probe["timeouts"] + probe["intervals"] + probe["frames"]) / wall * 60,
        "timers_per_min": (probe["timeouts"] + probe["intervals"]) / wall * 60,
        "frames_per_min": probe["frames"] / wall * 60,
        "api_per_min": {k: round(v / wall * 60, 1) for k, v in sorted(probe["api"].items())},
    }


def attribute(page, cdp, secs: float) -> dict:
    """Style recalcs per second each running animation causes on its own: all the others paused.

    Pausing one alone says little: while any animation the compositor can't run is going, the
    page is restyled at every frame anyway."""
    anims = page.evaluate("""async () => {   // a few looks: transitions come and go
      const out = {};
      for (let i = 0; i < 10; i++) { window.__animations(out); await new Promise(r => setTimeout(r, 200)); }
      return out;
    }""")
    base = window(page, cdp, secs)["style_per_s"]
    page.evaluate("window.__pause('*')")
    none = window(page, cdp, secs)["style_per_s"]
    page.evaluate("window.__pause(null)")
    for name, a in anims.items():
        page.evaluate("name => window.__pause({except: name})", name)
        a["style_per_s_alone"] = round(window(page, cdp, secs)["style_per_s"] - none, 1)
        page.evaluate("window.__pause(null)")
    return {"style_per_s_all": round(base, 1), "style_per_s_none": round(none, 1), "animations": anims}


def measure(pw_browser, app_url: str, theme: str, page_name: str, secs: float, start=None) -> dict:
    from mellow import config, session
    config.update_config(lambda c: c.update(ui_theme=theme))
    context = pw_browser.new_context(viewport={"width": 1280, "height": 900})
    context.add_init_script(PAGE_PROBE)
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(f"{app_url}/launch?t={session.launch_token()}")
    page.locator(".nav-item, [data-tour='nav']").first.wait_for(timeout=30_000)
    page.wait_for_timeout(4000)                      # the loading screen / splash, then the first fetches
    page.keyboard.press(str(PAGES.index(page_name) + 1))
    if start:
        start(page)
    page.wait_for_timeout(3000)
    cdp = context.new_cdp_session(page)
    cdp.send("Performance.enable")
    out = {"theme": theme, "page": page_name, "visible": window(page, cdp, secs)}
    out["attribution"] = attribute(page, cdp, min(secs, 5))
    page.evaluate("window.__setHidden(true)")
    page.wait_for_timeout(500)
    out["hidden"] = window(page, cdp, secs)
    page.evaluate("window.__setHidden(false)")
    page.wait_for_timeout(1000)
    context.close()
    assert not errors, errors
    return out


def report(r: dict) -> None:
    print(f"\n## {r['theme']} · {r['page']}")
    for key in ("visible", "hidden"):
        w = r[key]
        print(f"  {key:7}: busy {w['busy_pct']:.1f}%  script {w['script_ms_per_s']:.1f} ms/s  "
              f"style {w['style_per_s']:.1f}/s ({w['style_ms_per_s']:.1f} ms/s)  layouts {w['layouts_per_s']:.1f}/s  "
              f"wake-ups {w['wakeups_per_min']:.0f}/min (timers {w['timers_per_min']:.0f}, "
              f"frames {w['frames_per_min']:.0f})  API/min {w['api_per_min']}")
    a = r["attribution"]
    print(f"  animations: style {a['style_per_s_all']}/s with all, {a['style_per_s_none']}/s with none")
    for name, x in sorted(a["animations"].items(), key=lambda kv: -kv[1]["style_per_s_alone"]):
        print(f"    {name:28} ×{x['count']:<3} {'∞' if x['infinite'] else '1'} {'svg' if x['svg'] else 'html'}  "
              f"{','.join(x['props'])[:30]:30} alone +{x['style_per_s_alone']:>5}/s  {' '.join(x['where'])[:70]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--themes", default="classic,tactical")
    parser.add_argument("--pages", default=",".join(PAGES))
    parser.add_argument("--secs", type=float, default=30, help="length of each measured window")
    parser.add_argument("--downloading", action="store_true", help="a slow download runs the whole time")
    parser.add_argument("--json", help="also write the results here")
    args = parser.parse_args()
    if not (ROOT / "static" / "app.bundle.js").exists():
        print("static/ isn't built: python build_setup.py --frontend-only")
        return 1
    if args.downloading and not shutil.which("ffmpeg"):
        print("--downloading needs ffmpeg on PATH")
        return 1
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="mellow-idle-bench-") as tmp:
        tmp = Path(tmp)
        home, site, out = tmp / "home", tmp / "site", tmp / "out"
        for folder in (home, site, out):
            folder.mkdir()
        os.environ["HOME"] = os.environ["USERPROFILE"] = str(home)
        for var in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
            os.environ.pop(var, None)
        from mellow import config, jobs
        from mellow.version import APP_VERSION
        config.update_config(lambda c: c.update(output_dir=str(out), last_seen_version=APP_VERSION,
                                                update_check_on_launch=False, clipboard_watch=False,
                                                auto_sync_enabled=False))
        start = None
        site_httpd = None
        if args.downloading:
            bench._make_video(site, "long", 240)
            site_url, site_httpd = bench.serve(site, 200_000)

            def start(page):
                page.evaluate("""async url => {
                  const r = await fetch('/api/download', { method: 'POST', body: JSON.stringify({ url, mode: 'video' }),
                    headers: { 'Content-Type': 'application/json', 'X-Mellow-Token': sessionStorage.getItem('mellow-token') } });
                  if (!r.ok) throw new Error(await r.text());
                }""", f"{site_url}/watch/long.html")
        app_url, app_httpd = serve_app()
        results = []
        with sync_playwright() as pw:
            pw_browser = pw.chromium.launch(executable_path=os.environ.get("MELLOW_CHROMIUM") or None)
            for theme in args.themes.split(","):
                for page_name in args.pages.split(","):
                    with open(os.devnull, "w") as quiet, contextlib.redirect_stderr(quiet):
                        r = measure(pw_browser, app_url, theme, page_name, args.secs, start)
                    if args.downloading:
                        jobs.manager.cancel_active()
                        jobs.manager.wait_idle(60)
                    results.append(r)
                    report(r)
            pw_browser.close()
        app_httpd.shutdown()
        if site_httpd:
            site_httpd.shutdown()
        if args.json:
            Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
