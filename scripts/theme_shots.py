"""Screenshots of every screen of one theme, from scripts/screenshots.py's made-up demo data.

    python build_setup.py --frontend-only
    python scripts/theme_shots.py archive [out_dir] [--only feed,vault] [--video] [--height=2200]

Runs the real app in this process with a throw-away home folder (see screenshots.py), picks the theme
(config `ui_theme` and localStorage `mellow-theme`, as Config → APPEARANCE does) and visits every page:
the splash, the Feed (empty, a video analyzed, the options, a playlist downloading), the Queue, the Vault
(folders, a folder in each size and the list, the sync dialog), Analytics, Signal, Config, the GUIDE, a
toast and the victory overlay. Navigation goes by the page's visible name, so it works for any theme
whose navigation shows FEED, QUEUE, VAULT, ANALYTICS, SIGNAL and CONFIG. --video also records the
session (Playwright, .webm) for the motion; --height makes the window that tall, so a long page fits in
one picture (the pages scroll inside the window, so a full-page capture can't do it). For the theme PRs (.claude/skills/mellow-design/SKILL.md).
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screenshots as demo  # noqa: E402  (sets up the demo home before the app is imported)

VIEWPORT = {"width": 1440, "height": 900}


def site_info(url):
    """The demo site's answer, with the file name /api/info gives a single video (FILE NAME)"""
    info = demo.site_info(url)
    if not info.get("is_playlist"):
        info["file_name"] = "rainy window - lofi beats to study (2 hour mix)"
    return info
NAV = ".nav-item, .ar-tab, .st-entry, [data-nav]"


def main():
    from playwright.sync_api import sync_playwright

    from mellow import config, jobs, server, session

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    theme = args[0] if args else "classic"
    out = Path(args[1]) if len(args) > 1 else demo.ROOT / "theme-shots" / theme
    only = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--only=")), None)
    height = next((int(a.split("=", 1)[1]) for a in sys.argv if a.startswith("--height=")), None)
    viewport = {**VIEWPORT, "height": height} if height else VIEWPORT
    out.mkdir(parents=True, exist_ok=True)

    demo.build_vault()
    demo.build_history()
    demo.build_config()
    config.update_config(lambda c: c.update(ui_theme=theme))
    site = demo.HOME / "site"
    demo.covers_for_site(site)
    url, stop = demo.serve(server.init_app())
    session.start_instance(int(url.rsplit(":", 1)[1]), publish=False)
    tonight = jobs.next_time_of_day("02:00")
    for title in ("Synthwave Drive — new uploads", "Galaxy Postman — Opening (4K)"):
        jobs.manager.enqueue(f"https://www.youtube.com/watch?v={title[:6]}", str(demo.DOWNLOADS), {},
                             label=title, not_before=tonight)

    def want(name):
        return not only or any(name.startswith(o) for o in only)

    def shoot(page, name, wait=450):
        if not want(name):
            return
        page.wait_for_timeout(wait)
        page.screenshot(path=str(out / f"{name}.png"))
        print(f"  {name}.png")

    def go(page, label):
        page.locator(NAV).filter(has_text=label).first.click()
        page.wait_for_timeout(700)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=str(demo.CHROMIUM) if demo.CHROMIUM.exists() else None)
        ctx_opts = {"viewport": viewport}
        if "--video" in sys.argv:
            ctx_opts.update(record_video_dir=str(out / "video"), record_video_size=viewport)
        ctx = browser.new_context(**ctx_opts)
        ctx.add_init_script(f"try {{ localStorage.setItem('mellow-theme', {json.dumps(theme)}); }} catch (e) {{}}")
        page = ctx.new_page()
        page.route(demo.IMG_HOST + "**", lambda r: r.fulfill(path=str(site / r.request.url.rsplit("/", 1)[1])))
        page.route("**/api/info", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps(site_info(r.request.post_data_json["url"]))))
        page.route("**/api/download", lambda r: r.fulfill(
            status=200, content_type="application/json", body=json.dumps({"status": "queued", "job_id": "demo-rain"})))
        page.goto(f"{url}/launch?t={session.launch_token()}")
        shoot(page, "00-splash", wait=700)
        page.locator(NAV).first.wait_for()
        page.wait_for_timeout(1600)
        shoot(page, "01-feed-empty")

        box = page.get_by_placeholder("Paste a link")
        box.fill("https://www.youtube.com/watch?v=demo")
        box.press("Enter")
        page.locator("[data-tour=feed-file-name]").wait_for()
        shoot(page, "02-feed-video", wait=900)
        opts = page.locator("[data-tour=feed-options-btn]")
        if opts.count():   # a theme may show its options without a toggle
            opts.first.click()
            shoot(page, "03-feed-options", wait=600)
            opts.first.click()

        box.fill("https://www.youtube.com/playlist?list=PLdemoRain")
        box.press("Enter")
        page.wait_for_timeout(1200)
        shoot(page, "04-feed-playlist")
        page.locator("button:visible").filter(has_text=re.compile(r"^\s*download", re.I)).first.click()
        page.get_by_text("JUST DOWNLOAD").click()
        demo.play_download(server._push_progress, upto=4)
        shoot(page, "05-feed-downloading", wait=1200)

        go(page, "QUEUE")
        shoot(page, "06-queue", wait=600)

        go(page, "FEED")
        demo.finish_download(server._push_progress, start=4)
        page.locator(".victory-overlay, [data-victory]").first.wait_for()
        shoot(page, "07-victory-early", wait=500)
        shoot(page, "08-victory", wait=1500)
        page.locator(".victory-overlay, [data-victory]").first.wait_for(state="detached", timeout=12_000)

        go(page, "VAULT")
        shoot(page, "09-vault", wait=1500)
        page.get_by_text("Lofi Study Beats").first.click()
        page.wait_for_timeout(1500)
        shoot(page, "10-vault-folder")
        for size in ("SM", "LG", "☰"):
            btn = page.locator("[data-tour=vault-view]").get_by_text(size, exact=True)
            if btn.count():
                btn.first.click()
                shoot(page, f"11-vault-folder-{'list' if size == '☰' else size.lower()}", wait=900)
        sync = page.locator("[data-tour=vault-sync-options]")
        if sync.count():
            sync.first.click()
            shoot(page, "12-vault-sync-dialog", wait=900)
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        page.keyboard.press("g")
        shoot(page, "13-guide", wait=1400)
        page.keyboard.press("Escape")

        go(page, "ANALYTICS")
        shoot(page, "14-analytics", wait=1800)
        go(page, "SIGNAL")
        shoot(page, "15-signal", wait=1200)
        if want("15b"):
            # the first quick query, sent: the answer's table (EXECUTE / TRANSMIT / SEND, whatever the theme calls it)
            page.locator("[data-tour=signal-query] button:visible").filter(
                has_text=re.compile(r"execute|transmit|send|run", re.I)).first.click()
            shoot(page, "15b-signal-answer", wait=1200)
        go(page, "CONFIG")
        shoot(page, "16-config", wait=1200)
        appearance = page.locator("[data-tour=config-appearance]")
        if appearance.count():
            appearance.first.scroll_into_view_if_needed()
            shoot(page, "17-config-appearance", wait=600)
        ctx.close()
        browser.close()
    stop()


if __name__ == "__main__":
    t0 = time.monotonic()
    main()
    print(f"done in {time.monotonic() - t0:.0f}s")
