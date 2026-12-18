"""Browser smoke tests: the main flows, clicked through the real UI.

Real downloads (yt-dlp + ffmpeg) from the local media site; only the YouTube
search itself is faked. See conftest.py for what they need.
"""
import json
import re
import time
from unittest.mock import patch
from urllib.request import Request, urlopen

import pytest
from conftest import signed_in

pytestmark = pytest.mark.browser
expect = pytest.importorskip("playwright.sync_api").expect

DOWNLOAD_TIMEOUT_MS = 60_000


def _analyze(page, url):
    page.get_by_placeholder(re.compile("youtube", re.I)).fill(url)
    page.get_by_text("ANALYZE →").click()
    page.locator(".info-actions .btn-primary").wait_for(timeout=30_000)


def _notification(page, pattern):
    toast = page.locator(".notif", has_text=re.compile(pattern))
    toast.last.wait_for(timeout=DOWNLOAD_TIMEOUT_MS)
    return toast.last.inner_text()


def _files(folder):
    return sorted(p.name for p in folder.rglob("*") if p.is_file() and p.suffix != ".jpg")


def _wait_for_file(folder, prefix, timeout=DOWNLOAD_TIMEOUT_MS / 1000):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if folder.exists() and any(n.startswith(prefix) and n.endswith(".mp4") for n in _files(folder)):
            return
        time.sleep(0.3)
    raise AssertionError(f"no {prefix}*.mp4 in {folder}")


def _get(app_url, path):
    with urlopen(Request(app_url + path, headers=signed_in())) as resp:
        return json.loads(resp.read())


def test_download_a_video(page, media_site, downloads):
    _analyze(page, f"{media_site}/clip.mp4")
    page.locator(".info-actions .btn-primary").click()
    assert "clip" in _notification(page, "Download Complete")
    assert any(name.startswith("clip") for name in _files(downloads))
    # The finished item is listed with its file
    page.locator(".nav-item", has_text=re.compile("queue", re.I)).first.click()
    page.get_by_text("clip", exact=False).first.wait_for()


def test_playlist_without_an_unticked_item(page, media_site, downloads):
    _analyze(page, f"{media_site}/playlist")
    rows = page.locator(".pl-queue-item")
    expect(rows).to_have_count(3)
    picks = page.locator(".pending-picks").first
    picks.get_by_text("NONE").click()
    expect(page.locator(".pl-queue-check.on")).to_have_count(0)
    picks.get_by_text("ALL").click()
    rows.nth(1).click()                                   # untick the second
    expect(page.locator(".pl-queue-check.on")).to_have_count(2)
    expect(page.locator(".queue-list-header").first).to_contain_text("2 OF 3 SELECTED")
    page.locator(".info-actions .btn-primary").click()
    page.get_by_text("JUST DOWNLOAD").click()
    _notification(page, "Download Complete")
    names = _files(downloads)
    assert len(names) == 2, names
    assert not any("second" in name for name in names), names


def test_search_then_pick_a_result(page, media_site):
    results = [
        {"idx": i, "id": name, "title": f"Lofi beats — {name}", "url": f"{media_site}/{name}.mp4",
         "thumbnail": "", "duration": 2, "uploader": "Mellow Records", "view_count": 1000 * i}
        for i, name in enumerate(["clip", "third"], start=1)
    ]
    with patch("mellow.downloader.search", return_value=results) as search:
        box = page.get_by_placeholder(re.compile("youtube", re.I))
        box.fill("lofi beats")
        box.press("Enter")
        rows = page.locator(".search-result")
        expect(rows).to_have_count(2)
        assert search.call_args.args[0] == "lofi beats"
    rows.nth(1).click()
    page.locator(".info-actions .btn-primary").wait_for(timeout=30_000)
    assert box.input_value() == f"{media_site}/third.mp4"
    expect(page.get_by_label("File name")).to_have_value(re.compile("third"))   # the title, as the file's name


def test_search_results_ticked_together_download_together(page, media_site, downloads):
    results = [
        {"idx": i, "id": name, "title": f"Lofi beats — {name}", "url": f"{media_site}/{name}.mp4",
         "thumbnail": "", "duration": 2, "uploader": "Mellow Records", "view_count": 10}
        for i, name in enumerate(["clip", "second", "third"], start=1)
    ]
    with patch("mellow.downloader.search", return_value=results):
        box = page.get_by_placeholder(re.compile("youtube", re.I))
        box.fill("lofi beats")
        box.press("Enter")
        rows = page.locator(".search-result")
        expect(rows).to_have_count(3)
    rows.nth(0).locator(".search-check").click()
    rows.nth(2).locator(".search-check").click()
    page.get_by_role("button", name="LIST 2 →").click()
    expect(page.locator(".info-title")).to_contain_text('2 picked from "lofi beats"')
    page.locator(".info-actions .btn-primary").click()
    _notification(page, "Download Complete")
    names = _files(downloads)
    assert len(names) == 2 and not any("second" in n for n in names), names


def test_an_item_removed_from_a_running_download_is_skipped(page, media_site, downloads):
    """✕ only hid a pending item: it was downloaded anyway."""
    _analyze(page, f"{media_site}/playlist-long-first")
    page.locator(".info-actions .btn-primary").click()
    page.get_by_text("JUST DOWNLOAD").click()
    third = page.locator(".pl-queue-item", has_text="(3)")
    third.locator(".pl-queue-remove").click()            # while the slow first one downloads
    expect(third).to_have_count(0)
    _notification(page, "Download Complete")
    names = _files(downloads)
    assert len(names) == 2 and not any("(3)" in n for n in names), names


def test_a_video_copied_from_a_mix_is_analyzed_alone(page):
    """A link copied while a Mix plays names the video and the Mix; analyzing
    it used to load the whole Mix (some 50 songs) for the one song wanted."""
    video = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    mix = video + "&list=RDdQw4w9WgXcQ&start_radio=1"

    def fake_info(url, cookie_opts=None, **_):
        if "list=" in url:
            return {"title": "Mix - Rick Astley", "is_playlist": True, "playlist_count": 2, "platform": "YouTube",
                    "items": [{"idx": i, "id": f"v{i}", "title": f"Song {i}", "url": f"https://youtu.be/v{i}"}
                              for i in (1, 2)]}
        return {"title": "Never Gonna Give You Up", "id": "dQw4w9WgXcQ", "is_playlist": False,
                "platform": "YouTube", "duration": 213, "webpage_url": url}

    with patch("mellow.downloader.get_video_info", side_effect=fake_info) as info:
        _analyze(page, mix)
        box = page.get_by_placeholder(re.compile("youtube", re.I))
        assert info.call_args.args[0] == video
        expect(box).to_have_value(video)                    # what DOWNLOAD will send
        expect(page.locator(".info-title")).to_contain_text("Never Gonna Give You Up")
        chip = page.locator("[data-tour=feed-from-list]")
        expect(chip).to_contain_text("FROM A YOUTUBE MIX")

        chip.get_by_text("THE WHOLE MIX").click()
        expect(page.locator(".pl-queue-item")).to_have_count(2)
        assert info.call_args.args[0] == mix
        expect(box).to_have_value(mix)
        expect(page.locator("[data-tour=feed-from-list]")).to_have_count(0)


def test_cancel_a_running_download(page, app_url, media_site, downloads):
    _analyze(page, f"{media_site}/slow/long.mp4")   # served at ~250 KB/s
    page.locator(".info-actions .btn-primary").click()
    page.get_by_text("CANCEL", exact=True).click(timeout=30_000)
    _notification(page, "Cancelled")
    statuses = [job["status"] for job in _get(app_url, "/api/queue/status")["jobs"]]
    assert "cancelled" in statuses, statuses
    assert not any(name.endswith(".mp4") for name in _files(downloads))


# The page's progress stream, with a switch that drops what it receives:
# events sent while the connection is down never reach the page
DROPPABLE_EVENTS = """
const Real = window.EventSource;
window.__dropEvents = false;
window.EventSource = class extends Real {
  set onmessage(fn) { super.onmessage = e => { if (!window.__dropEvents) fn(e); }; }
  get onmessage() { return super.onmessage; }
};
"""


def test_a_download_that_ends_unseen_doesnt_stay_on_downloading(page, app_url, media_site, downloads):
    page.add_init_script(DROPPABLE_EVENTS)
    page.reload()
    page.locator(".nav-item").first.wait_for()
    _analyze(page, f"{media_site}/slow/long.mp4")   # served at ~250 KB/s
    page.locator(".info-actions .btn-primary").click()
    cancel = page.get_by_text("CANCEL", exact=True)
    cancel.wait_for(timeout=30_000)
    page.evaluate("window.__dropEvents = true")
    # The download ends on the server; the page hears nothing of it
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT_MS / 1000
    while time.monotonic() < deadline:
        statuses = [job["status"] for job in _get(app_url, "/api/queue/status")["jobs"]]
        if statuses and statuses[-1] == "complete":
            break
        time.sleep(0.5)
    else:
        raise AssertionError(f"the download didn't finish: {statuses}")
    # The page re-reads the job list while it shows a download running
    assert "long" in _notification(page, "Download Complete")
    expect(cancel).to_have_count(0, timeout=5_000)


def test_add_a_playlist_to_the_vault(page, app_url, media_site, downloads):
    page.locator(".nav-item", has_text=re.compile("vault", re.I)).first.click()
    page.get_by_text("ADD PLAYLIST", exact=True).click()
    page.get_by_placeholder("My Playlist").fill("Test Mix")
    page.get_by_placeholder("https://youtube.com/playlist?list=...").fill(f"{media_site}/playlist")
    page.get_by_text("ADD TO VAULT", exact=True).click()
    page.get_by_text("Test Mix").first.wait_for()
    entry = next(e for e in _get(app_url, "/api/library") if e["name"] == "Test Mix")
    assert entry["url"] == f"{media_site}/playlist"


def test_a_download_that_ends_within_one_batch_of_messages_frees_the_button(page, app_url, media_site, downloads):
    # A short clip can start and finish between two batches of progress messages (EVENT_BATCH_MS):
    # the panel goes from idle to idle in one render, and the button stayed on STARTING for good.
    # The page's clock holds the batch until the job has ended, so every message lands in one
    _analyze(page, f"{media_site}/clip.mp4")
    page.clock.install()
    page.clock.pause_at(time.time() + 3600)
    button = page.locator(".info-actions .btn-primary")
    button.click()
    expect(button).to_have_text("STARTING...")
    deadline = time.monotonic() + DOWNLOAD_TIMEOUT_MS / 1000
    while not any(j["status"] == "complete" for j in _get(app_url, "/api/queue/status")["jobs"]):
        assert time.monotonic() < deadline, "the download didn't end"
        time.sleep(0.2)
    time.sleep(0.5)                                  # its last messages reach the page
    page.clock.run_for(1000)
    expect(button).to_be_enabled()
    expect(button).not_to_have_text("STARTING...")


def test_save_to_a_folder_then_recall_it_with_the_arrows(page, media_site, downloads):
    music, videos = downloads / "Music", downloads / "Videos"
    save_to = page.locator(".save-to-row input")
    for folder, clip in ((music, "clip"), (videos, "third")):
        save_to.fill(str(folder))
        save_to.press("Enter")
        _analyze(page, f"{media_site}/{clip}.mp4")
        page.locator(".info-actions .btn-primary").click()
        _wait_for_file(folder, clip)
    assert not any(p.suffix == ".mp4" for p in downloads.glob("*"))    # nothing in the default folder

    # Like a terminal prompt: ↑ older, ↓ newer, Esc back to what was typed
    save_to.fill("")
    menu = page.locator(".folder-menu .folder-opt")
    expect(menu).to_have_count(2)
    save_to.press("ArrowUp")
    expect(save_to).to_have_value(str(videos))
    expect(page.locator(".folder-opt.active")).to_contain_text("Videos")
    save_to.press("ArrowUp")
    expect(save_to).to_have_value(str(music))
    save_to.press("ArrowUp")                         # the oldest: stays
    expect(save_to).to_have_value(str(music))
    save_to.press("ArrowDown")
    expect(save_to).to_have_value(str(videos))
    save_to.press("Escape")
    expect(save_to).to_have_value("")
    expect(page.locator(".folder-menu")).to_have_count(0)

    # Typing narrows the list; Enter keeps the pick
    save_to.fill("mus")
    expect(menu).to_have_count(1)
    save_to.press("ArrowUp")
    save_to.press("Enter")
    expect(save_to).to_have_value(str(music))
    expect(page.locator(".folder-menu")).to_have_count(0)

    # The history is the server's: it survives a reload (and a restart)
    page.reload()
    save_to.fill("")
    save_to.press("ArrowUp")
    expect(save_to).to_have_value(str(videos))
    page.locator(".folder-opt", has_text="Music").click()
    expect(save_to).to_have_value(str(music))


def test_a_new_release_shows_in_the_status_bar_and_updates_from_there(page, app_url):
    offer = {"current": "2.3.0", "latest": "9.9.9", "update_available": True, "can_install": True,
             "install_kind": "windows-installer", "install_note": None, "download_size": 40_000_000}
    installs = []
    page.route("**/api/check-app-update", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps(offer)))
    page.route("**/api/app-update/install", lambda r: (installs.append(r.request.post_data_json),
               r.fulfill(status=200, content_type="application/json", body='{"status": "updating"}')))
    page.reload()                                  # the launch check
    chip = page.locator(".sb-update")
    expect(chip).to_contain_text("9.9.9")
    expect(page.locator(".notif", has_text="9.9.9 Available")).to_be_visible()
    chip.click()
    for _ in range(50):
        if installs:
            break
        page.wait_for_timeout(100)
    assert installs == [{"force": False}]


def test_get_ffmpeg_from_the_prompt_with_progress_in_the_status_bar(page, app_url):
    from mellow import server
    system = dict(_get(app_url, "/api/system"), ffmpeg=False, ffmpeg_path=None, ffmpeg_installable=True)
    installs = []
    page.route("**/api/system", lambda r: r.fulfill(status=200, content_type="application/json",
                                                    body=json.dumps(system)))
    page.route("**/api/ffmpeg/install", lambda r: (installs.append(1), r.fulfill(
        status=200, content_type="application/json", body='{"status": "installing"}')))
    page.reload()
    prompt = page.locator(".notif", has_text="FFmpeg Missing")
    expect(prompt).to_be_visible()
    prompt.get_by_text("GET FFMPEG").click()
    assert installs == [1]

    # The server's progress events drive the status bar
    segment = page.locator(".statusbar .sb-update", has_text="FFMPEG")
    for event in ({"stage": "downloading", "pct": 42, "version": "9.0"},
                  {"stage": "installing", "version": "9.0"}):
        server._push_progress({"status": "ffmpeg_install", **event})
        expect(segment).to_contain_text("42%" if event["stage"] == "downloading" else "INSTALLING")
    system.update(ffmpeg=True, ffmpeg_path="/home/me/.mellow_dlp_ffmpeg/ffmpeg", ffmpeg_installed_by_app=True)
    server._push_progress({"status": "ffmpeg_install", "stage": "done", "version": "9.0",
                           "detail": "ffmpeg version n9.0.2"})
    expect(page.locator(".notif", has_text="FFmpeg Installed")).to_be_visible()
    # Installed: the action goes, and the quiet system marks say FFmpeg is there
    expect(segment).to_have_count(0)
    expect(page.locator(".statusbar .sb-sys")).to_have_attribute("title", re.compile("FFmpeg /home/me/.mellow_dlp_ffmpeg/ffmpeg"))


def test_whats_new_shows_once_after_an_update_and_from_config(page, app_url):
    from mellow import config
    from mellow.version import APP_VERSION
    config.update_config(lambda c: c.update(last_seen_version="0.0.1"))   # as if just updated
    page.reload()
    modal = page.locator(".modal-box", has_text="WHAT'S NEW")
    expect(modal).to_be_visible()
    expect(modal.locator(".wn-version").first).to_contain_text(APP_VERSION)
    expect(modal.locator(".wn-current")).to_have_count(1)
    modal.get_by_text("NICE").click()
    expect(modal).to_have_count(0)

    page.reload()                                                          # once only
    page.locator(".nav-item").first.wait_for()
    page.wait_for_timeout(1000)
    expect(modal).to_have_count(0)

    page.locator(".nav-item", has_text=re.compile("config", re.I)).first.click()
    page.get_by_text("WHAT'S NEW", exact=True).click()                     # every release
    expect(modal.locator(".wn-release")).to_have_count(len(__import__("mellow.changelog").changelog.load()))


def _step_to(page, title):
    """Step through the guide at a reading pace (each step settles) until `title`."""
    for _ in range(20):
        if page.locator(".tour-card .tour-title").inner_text() == title:
            return
        page.keyboard.press("ArrowRight")
        page.wait_for_timeout(800)
    raise AssertionError("no guide step " + title)


def test_the_guide_walks_through_a_page(page, downloads):
    page.locator(".topbar-guide").click()
    card = page.locator(".tour-card")
    expect(card.locator(".tour-count")).to_have_text(re.compile(r"^1 / \d+$"))
    expect(card.locator(".tour-title")).to_have_text("Paste a link")
    expect(page.locator(".tour-spot")).not_to_have_class(re.compile("none"))
    # The format step opens the collapsed OPTIONS panel to point at it
    expect(page.locator(".opts-panel")).not_to_have_class(re.compile("open"))
    _step_to(page, "Format and quality")
    expect(page.locator(".opts-panel")).to_have_class(re.compile("open"))
    # Nothing analyzed yet: that step says when it shows up
    _step_to(page, "Before you download")
    expect(card.locator(".tour-missing")).to_have_text(re.compile("after ANALYZE"))
    # …with a made-up sample of what it will show
    expect(card.locator(".tour-ex")).to_contain_text("ALREADY DOWNLOADED")
    page.keyboard.press("Escape")
    expect(page.locator(".tour-root")).to_have_count(0)
    # The panels it opened are closed again
    expect(page.locator(".opts-panel")).not_to_have_class(re.compile("open"))
    expect(page.locator(".opts-adv-body").last).not_to_have_class(re.compile("open"))


def test_the_guide_survives_fast_key_presses(page, downloads):
    page.keyboard.press("g")
    card = page.locator(".tour-card")
    # Rush through the steps that open OPTIONS: each used to click its toggle
    # again while it was still opening, closing it
    for _ in range(5):
        page.keyboard.press("ArrowRight")
    expect(card.locator(".tour-title")).to_have_text("Presets")
    page.wait_for_timeout(1500)
    expect(page.locator(".opts-panel")).to_have_class(re.compile("open"))
    expect(page.locator(".tour-spot")).not_to_have_class(re.compile("none"))


def test_the_guide_has_a_tour_for_an_open_vault_folder(page, downloads):
    (downloads / "Lofi").mkdir()
    (downloads / "Lofi" / "a.mp4").write_bytes(b"\0" * 1024)
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Lofi").click()
    page.locator(".vault-breadcrumb").wait_for()
    page.keyboard.press("g")
    expect(page.locator(".tour-tag")).to_have_text("GUIDE · VAULT FOLDER")
    # Leaving the page (2 = Queue) closes the guide; so does a click outside the card
    page.keyboard.press("2")
    expect(page.locator(".tour-root")).to_have_count(0)
    page.keyboard.press("g")
    expect(page.locator(".tour-tag")).to_have_text("GUIDE · QUEUE")
    page.mouse.click(5, 5)
    expect(page.locator(".tour-root")).to_have_count(0)


def test_a_big_vault_folder_loads_only_the_thumbnails_on_screen(page, downloads):
    folder = downloads / "Big"
    folder.mkdir()
    for i in range(150):
        (folder / f"clip {i:03d}.mp4").write_bytes(b"\0" * 1024)
        (folder / f"clip {i:03d}.jpg").write_bytes(b"\xff\xd8\xff\xd9")
    asked = []
    page.on("request", lambda r: "/api/vault/thumb" in r.url and asked.append(r.url))
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    asked.clear()
    page.locator(".vault-folder-card", has_text="Big").click()
    expect(page.locator(".lib-card")).to_have_count(150)
    page.wait_for_timeout(1500)
    # Only the thumbnails themselves: it used to ask for a guessed URL (the
    # video's own path) first, then the right one. And only the cards on
    # screen, not all 150 (the folder card's mosaic shows the first four too)
    assert all(".jpg" in u for u in asked), [u for u in asked if ".jpg" not in u][:3]
    assert 0 < len(set(asked)) < 100, len(set(asked))


@pytest.mark.needs_module("mutagen")
def test_retag_a_folder_of_songs_from_the_vault(page, downloads):
    import shutil
    import subprocess
    folder = downloads / "Road Trip"
    folder.mkdir()
    for name in ("One", "Two"):
        subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "sine=duration=1",
                        "-metadata", "artist=Lofi Girl - Topic", str(folder / f"{name}.mp3")], check=True)
    (folder / "clip.mp4").write_bytes(b"\0" * 1024)
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Road Trip").click()
    page.locator("[data-tour=vault-retag]").click()
    dialog = page.locator(".modal-box", has_text="RE-TAG")
    expect(dialog).to_contain_text("the folder's name")       # no linked playlist: no track numbers offered
    dialog.get_by_text("RE-TAG 2 FILES").click()
    assert "2 files tagged" in _notification(page, "Tags Updated")
    import mutagen
    tags = mutagen.File(str(folder / "One.mp3"), easy=True)
    assert tags["album"] == ["Road Trip"] and tags["artist"] == ["Lofi Girl"]


def test_a_cards_menu_stays_inside_the_window(page, downloads):
    """The ⋯ menu of a card in the last column opened past the window's edge:
    only its icons showed, the labels were cut off."""
    folder = downloads / "Mix"
    folder.mkdir()
    for i in range(12):
        (folder / f"Song {i:02d}.mp3").write_bytes(b"\0" * 1024)
    page.set_viewport_size({"width": 1180, "height": 780})
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Mix").click()
    cards = page.locator(".lib-card")
    expect(cards).to_have_count(12)
    # The right-most card of the first row, and the last card of all
    tops = cards.evaluate_all("cs => cs.map(c => c.getBoundingClientRect().top)")
    last_in_row = max(i for i, t in enumerate(tops) if t == tops[0])
    for index in (last_in_row, 11):
        cards.nth(index).scroll_into_view_if_needed()
        cards.nth(index).locator(".lib-menu").click()
        menu = page.locator(".ctx-menu")
        expect(menu).to_contain_text("Delete")
        box = menu.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 1180, box
        assert box["y"] >= 0 and box["y"] + box["height"] <= 780, box
        page.mouse.click(5, 5)
        expect(menu).to_have_count(0)


def test_a_vault_sync_that_brought_new_songs_is_celebrated(page, media_site, downloads):
    """Only Feed playlist downloads used to end with Mellow's celebration;
    SYNC NOW (and auto-sync) finished without it."""
    from mellow import config
    folder = downloads / "Lofi Beats"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [f"{media_site}/playlist"]}))
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Lofi Beats").click()
    page.locator("[data-tour=vault-sync]").click()
    overlay = page.locator(".victory-overlay")
    overlay.wait_for(timeout=DOWNLOAD_TIMEOUT_MS)
    expect(overlay).to_contain_text("Lofi Beats")
    overlay.click()
    expect(overlay).to_have_count(0, timeout=5000)


def test_a_sync_shows_what_it_reads_and_what_it_downloads(page, media_site, downloads):
    """A sync used to list the whole playlist as QUEUED, the songs the folder
    already had too: the Queue now shows what reading the playlist found."""
    from mellow import config, vault
    folder = downloads / "Slow Mix"
    folder.mkdir()
    url = f"{media_site}/playlist-slow"
    first = vault._read_playlists([url], None)[0][0]["entries"][0]
    (folder / "mellow_archive.txt").write_text(vault.archive_key(first) + "\n", encoding="utf-8")
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [url]}))
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Slow Mix").click()
    page.locator("[data-tour=vault-sync]").click()
    page.locator(".nav-item", has_text="QUEUE").click()
    banner = page.locator(".sync-plan-bar", has_text="PLAYLIST READ")
    banner.wait_for(timeout=DOWNLOAD_TIMEOUT_MS)
    expect(banner).to_contain_text("PLAYLIST READ · 3")
    expect(banner).to_contain_text("1 ALREADY IN FOLDER")
    expect(banner).to_contain_text("2 TO DOWNLOAD")
    page.locator(".q-tab", has_text="IN FOLDER (1)").click()
    expect(page.locator(".pl-queue-have")).to_have_count(1)
    toast = page.locator(".notif", has_text="Sync Complete")
    toast.wait_for(timeout=DOWNLOAD_TIMEOUT_MS)
    expect(toast).to_contain_text("2 new · 1 already in the folder")
    expect(page.locator(".sync-plan-bar")).to_have_count(0)


def test_a_folder_picked_by_mistake_moves_with_its_playlist(page, media_site, downloads, tmp_path):
    """Someone picked the wrong folder for a playlist: ⇄ MOVE takes it, its
    files and its link elsewhere, and the next sync downloads nothing again."""
    from mellow import config, jobs
    folder = downloads / "Wrong Place"
    folder.mkdir()
    target = tmp_path / "Music"
    target.mkdir()
    url = f"{media_site}/playlist"
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [url]}))
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text="Wrong Place").click()
    page.locator("[data-tour=vault-sync]").click()
    page.locator(".victory-overlay").wait_for(timeout=DOWNLOAD_TIMEOUT_MS)
    page.locator(".victory-overlay").click()
    assert jobs.manager.wait_idle(60)
    # The open folder shows what the sync brought (it stayed "no media here")
    expect(page.locator(".lib-grid .lib-card")).to_have_count(3)
    with patch("mellow.desktop.ask_folder", return_value=str(target)), \
            patch("mellow.desktop.tkinter_available", True):
        page.locator("[data-tour=vault-move]").click()
        page.locator("[data-tour=vault-move-go]").click()
    _notification(page, "Folder Moved")
    moved = target / "Wrong Place"
    assert not folder.exists() and len(_files(moved)) == 4      # 3 clips + the archive
    expect(page.locator(".vault-breadcrumb")).to_contain_text(re.compile("wrong place", re.I))
    assert config.load_config()["vault_playlists"] == {str(moved): [url]}
    page.locator("[data-tour=vault-sync]").click()
    _notification(page, "Up To Date")


def _open_folder(page, name):
    page.locator(".nav-item", has_text="VAULT").click()
    page.get_by_title("Refresh vault").click()
    page.locator(".vault-folder-card", has_text=name).click()
    page.locator(".vault-breadcrumb").wait_for()


def test_sync_options_picked_in_the_dialog_stay_with_the_folder(page, media_site, downloads):
    """A tester picked AUDIO / WAV in SYNC OPTIONS, left the dialog and pressed
    the folder's SYNC NOW: the sync came down as video, with the options the
    playlist was first downloaded with from the Feed."""
    from mellow import analytics, config, jobs
    folder = downloads / "Fallout Radio"
    folder.mkdir()
    url = f"{media_site}/playlist"
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [url]}))
    analytics.upsert_library_entry({"id": "radio", "name": "Fallout Radio", "url": url, "folder": str(downloads),
                                    "folder_name": "Fallout Radio", "mode": "VIDEO", "quality": "1080p",
                                    "container": "mp4"})
    _open_folder(page, "Fallout Radio")
    page.get_by_role("button", name="SYNC OPTIONS").click()
    dialog = page.locator(".modal-box")
    dialog.locator(".opts-tab", has_text="AUDIO ONLY").click()
    dialog.get_by_text("WAV", exact=True).click()
    expect(dialog).to_contain_text("saved for this folder")
    dialog.get_by_role("button", name="CLOSE").click()
    page.locator("[data-tour=vault-sync]").click()
    _notification(page, "Sync Complete")
    assert jobs.manager.wait_idle(DOWNLOAD_TIMEOUT_MS / 1000)
    media = sorted(p.suffix for p in folder.iterdir() if p.suffix in (".wav", ".mp4", ".mkv"))
    assert media == [".wav"] * 3


def _mirror_folder(downloads, url):
    """A folder whose playlist was added with SYNC MODE: MIRROR."""
    from mellow import analytics, config
    folder = downloads / "Mirrored"
    folder.mkdir()
    config.update_config(lambda c: c.update(vault_playlists={str(folder): [url]}))
    analytics.upsert_library_entry({"id": "mir", "name": "Mirrored", "url": url, "folder": str(downloads),
                                    "folder_name": "Mirrored", "mode": "VIDEO", "quality": "1080p",
                                    "container": "mp4", "sync_mode": "mirror"})
    return folder


def test_a_mirror_playlist_opens_its_sync_options_on_mirror_and_previews_first(page, media_site, downloads):
    """ADD PLAYLIST saved MIRROR and nothing read it: the dialog opened on ADD
    ONLY and its SYNC NOW downloaded. Now it opens on MIRROR and shows the diff."""
    from mellow import jobs
    folder = _mirror_folder(downloads, f"{media_site}/playlist")
    (folder / "Gone from the playlist.mp4").write_bytes(b"\0" * 64)
    _open_folder(page, "Mirrored")
    with patch("mellow.server._enqueue_job") as enqueued:
        page.get_by_role("button", name="SYNC OPTIONS").click()
        dialog = page.locator(".modal-box")
        expect(dialog.locator(".pill.active", has_text="MIRROR")).to_have_count(1)
        dialog.get_by_role("button", name="PREVIEW MIRROR").click()
        expect(dialog).to_contain_text("MIRROR DIFF", timeout=30_000)
        expect(dialog).to_contain_text("new item(s) will be downloaded")
        expect(dialog.get_by_role("button", name="APPLY MIRROR")).to_be_visible()
        enqueued.assert_not_called()                  # a diff, not a download
    assert sorted(p.name for p in folder.iterdir()) == ["Gone from the playlist.mp4"]
    assert jobs.manager.wait_idle(5)


def test_a_mirror_playlist_synced_with_sync_now_says_it_only_added(page, media_site, downloads):
    """The folder's plain SYNC NOW stays add-only for a MIRROR playlist, and says so."""
    from mellow import jobs
    folder = _mirror_folder(downloads, f"{media_site}/playlist")
    (folder / "Gone from the playlist.mp4").write_bytes(b"\0" * 64)
    page.locator(".nav-item", has_text="VAULT").click()
    page.locator("[data-tour=vault-add]").click()
    expect(page.get_by_test_id("mirror-hint")).to_contain_text("asks first")
    page.locator(".modal-box").get_by_role("button", name="CANCEL").click()
    _open_folder(page, "Mirrored")
    page.locator("[data-tour=vault-sync]").click()
    text = _notification(page, "Sync Complete")
    assert "mirror runs from SYNC OPTIONS" in text
    assert jobs.manager.wait_idle(DOWNLOAD_TIMEOUT_MS / 1000)
    assert (folder / "Gone from the playlist.mp4").exists()     # nothing deleted
    assert len([p for p in folder.iterdir() if p.suffix == ".mp4"]) == 4
    expect(page.locator(".notif", has_text="mirror runs from SYNC OPTIONS")).to_have_count(1)


def test_type_how_many_to_randomize_and_play_the_whole_folder(page, downloads, monkeypatch):
    from mellow import vault
    played = []
    monkeypatch.setattr(vault, "launch_playlist", lambda paths, open_fn: played.append(paths) or "vlc_direct")
    folder = downloads / "Mixtape"
    folder.mkdir()
    for name in ("b song", "a song", "c song", "d song"):
        (folder / f"{name}.mp3").write_bytes(b"\0" * 64)
    _open_folder(page, "Mixtape")
    count = page.get_by_label("How many files to pick")
    count.fill("3")
    page.get_by_role("button", name="PICK").click()
    expect(page.locator(".randomizer-bar")).to_contain_text("3 selected")
    count.fill("40")                       # more than the folder has: the whole folder
    expect(count).to_have_value("4")
    page.locator("[data-tour=vault-play-all]").click()
    _notification(page, "Playing")
    assert [p.rsplit("/", 1)[-1].rsplit("\\", 1)[-1] for p in played[0]] == \
        ["a song.mp3", "b song.mp3", "c song.mp3", "d song.mp3"]
    page.locator(".vault-lib-search").fill("c ")
    page.locator("[data-tour=vault-play-all]").click()
    expect(page.locator(".notif", has_text="1 files opened")).to_have_count(1, timeout=10_000)
    assert [p.rsplit("/", 1)[-1] for p in played[1]] == ["c song.mp3"]


def _selected(page):
    return sorted(el.get_attribute("data-select-key").rsplit("/", 1)[-1]
                  for el in page.locator("[data-select-key].file-selected").all())


def _drag(page, start, end):
    page.mouse.move(*start)
    page.mouse.down()
    page.mouse.move(*end, steps=8)
    page.mouse.up()


def _middle(locator):
    box = locator.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_list_view_and_selecting_files_like_a_file_explorer(page, downloads, monkeypatch):
    """A tester asked for a compact view and file-explorer selection: drag a
    rectangle, Ctrl+click, Shift+click, Ctrl+A, Esc, Delete."""
    from mellow import vault
    played = []
    monkeypatch.setattr(vault, "launch_playlist", lambda paths, open_fn: played.append(paths) or "vlc_direct")
    folder = downloads / "Crate"
    folder.mkdir()
    names = [f"{c} song.mp3" for c in "abcdef"]
    for name in names:
        (folder / name).write_bytes(b"\0" * 64)
    (downloads / "Other").mkdir()
    (downloads / "Other" / "z song.mp3").write_bytes(b"\0" * 64)
    _open_folder(page, "Crate")
    page.locator(".pill", has_text="LIST").click()
    rows = page.locator(".lib-row")
    expect(rows).to_have_count(6)

    # A rectangle from the 2nd row's name down to the 4th's
    row = {n: page.locator(f"[data-select-key$='{n}']") for n in names}
    _drag(page, _middle(row["b song.mp3"]), _middle(row["d song.mp3"]))
    expect(page.locator(".vault-sel-count")).to_have_text("3 SELECTED")
    assert _selected(page) == ["b song.mp3", "c song.mp3", "d song.mp3"]

    row["f song.mp3"].click(modifiers=["Control"])                     # one more
    assert _selected(page) == ["b song.mp3", "c song.mp3", "d song.mp3", "f song.mp3"]
    row["e song.mp3"].click(modifiers=["Shift"])                       # range from the last one clicked
    assert _selected(page) == ["e song.mp3", "f song.mp3"]
    page.keyboard.press("Escape")
    expect(page.locator(".vault-sel-hint")).to_be_visible()
    page.keyboard.press("Control+a")
    expect(page.locator(".vault-sel-count")).to_have_text("6 SELECTED")

    page.get_by_role("button", name="▶ PLAY (6)").click()
    _notification(page, "Playing")
    assert sorted(p.rsplit("/", 1)[-1] for p in played[0]) == names

    # Delete asks first
    page.keyboard.press("Delete")
    dialog = page.locator(".modal-box")
    expect(dialog).to_contain_text("6 files")
    dialog.get_by_role("button", name="CANCEL").click()
    assert sorted(p.name for p in folder.iterdir()) == names

    # A click on empty space lets go; in the cards, dragging works the same
    box = page.locator(".vault-files").bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] - 8)
    expect(page.locator(".vault-sel-hint")).to_be_visible()
    page.locator(".pill", has_text="SM").click()
    cards = page.locator(".lib-card")
    expect(cards).to_have_count(6)
    _drag(page, _middle(cards.nth(0)), _middle(cards.nth(1)))
    assert _selected(page) == ["a song.mp3", "b song.mp3"]
    page.locator(".btn-danger", has_text="DELETE (2)").click()
    page.locator(".modal-box").get_by_role("button", name="DELETE 2 PERMANENTLY").click()
    expect(cards).to_have_count(4)
    assert sorted(p.name for p in folder.iterdir() if p.suffix == ".mp3") == names[2:]

    # A selection stays with its folder
    page.keyboard.press("Control+a")
    expect(page.locator(".vault-sel-count")).to_have_text("4 SELECTED")
    page.locator(".vbc-root").click()
    page.locator(".vault-folder-card", has_text="Other").click()
    expect(page.locator(".lib-card")).to_have_count(1)
    expect(page.locator(".vault-sel-hint")).to_be_visible()


def test_a_selection_rectangle_starts_in_the_toolbars_empty_space(page, downloads):
    """The tester's next ask: the empty space right of the toolbar starts a
    rectangle too, not only the files themselves."""
    folder = downloads / "SIM"
    folder.mkdir()
    for name in ("1JZ_sweep", "FLAT6_sweep", "RB26_sweep", "SR20_sweep"):
        (folder / f"{name}.wav").write_bytes(b"\0" * 64)
    _open_folder(page, "SIM")
    page.locator(".pill", has_text="LIST").click()
    bar = page.locator(".randomizer-bar").bounding_box()
    second = page.locator(".lib-row").nth(1)
    _drag(page, (bar["x"] + bar["width"] - 30, bar["y"] + bar["height"] / 2), _middle(second))
    expect(page.locator(".vault-sel-count")).to_have_text("2 SELECTED")
    assert _selected(page) == ["1JZ_sweep.wav", "FLAT6_sweep.wav"]
    # …and from the empty room below the last file, upwards
    rows = page.locator(".lib-row")
    below = rows.nth(3).bounding_box()
    page.keyboard.press("Escape")
    _drag(page, (below["x"] + below["width"] / 2, below["y"] + below["height"] + 120), _middle(rows.nth(2)))
    assert _selected(page) == ["RB26_sweep.wav", "SR20_sweep.wav"]


def test_rename_the_file_before_downloading(page, media_site, downloads):
    """There was no way to name a file after ANALYZE: it took the template's
    name. The title is now the file name, edited in place: it starts with that
    name and the download uses what's typed."""
    _analyze(page, f"{media_site}/intro/clip")
    name = page.get_by_label("File name")
    expect(name).to_have_value("Intro (1)")                  # what the template gives (the test site's title)
    expect(page.locator(".info-filename-ext")).to_have_text(".mp4")
    name.fill("Take 2: the good one.mp4")                   # a typed extension isn't doubled
    page.locator(".info-actions .btn-primary").click()
    _notification(page, "Download Complete")
    assert [p.name for p in downloads.iterdir() if p.suffix == ".mp4"] == ["Take 2： the good one.mp4"]

    # A new analysis starts from its own name; ↺ goes back to the template's
    _analyze(page, f"{media_site}/intro/second")
    expect(name).to_have_value("Intro (1)")
    name.fill("Something else")
    page.locator(".info-filename-reset").click()
    expect(name).to_have_value("Intro (1)")
    name.fill("Something else")                              # Esc goes back too
    name.press("Escape")
    expect(name).to_have_value("Intro (1)")


# Every element's box and look, to compare two moments of the same page (scrolled back to the top first:
# focusing a control scrolls it into view)
_UNSCROLL = "document.querySelectorAll('*').forEach(e => { if (e.scrollTop) e.scrollTop = 0; });"
_SNAPSHOT_JS = """() => { """ + _UNSCROLL + """ return [...document.querySelectorAll('.app *')].map(e => {
  const r = e.getBoundingClientRect(), s = getComputedStyle(e);
  return [e.tagName, e.className && String(e.className), Math.round(r.x), Math.round(r.y), Math.round(r.width),
          Math.round(r.height), s.color, s.backgroundColor, s.backgroundImage, s.boxShadow, s.borderColor, s.fontFamily];
}); }"""
_LAYOUT_JS = "() => { " + _UNSCROLL + " return [...document.querySelectorAll('.app *')].map(e => { " \
             "const r = e.getBoundingClientRect(); " \
             "return [e.tagName, Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; }); }"


def test_classic_has_a_light_version_that_changes_only_the_colours(page, app_url):
    from mellow import config
    page.locator(".nav-item", has_text=re.compile("config", re.I)).first.click()
    card = page.locator(".theme-card", has_text="Classic")
    expect(card).to_have_count(1)                                   # one card for the two versions
    expect(page.locator(".theme-card", has_text="Classic Light")).to_have_count(0)
    dark, light = card.get_by_role("button", name="Classic dark"), card.get_by_role("button", name="Classic light")
    expect(dark).to_have_attribute("aria-pressed", "true")
    page.mouse.move(0, 0)
    page.wait_for_timeout(500)                                      # the page has settled (counts, toasts)
    classic = page.evaluate(_SNAPSHOT_JS)
    classic_layout = page.evaluate(_LAYOUT_JS)

    light.focus()                                                   # the keyboard can switch
    page.keyboard.press("Enter")
    expect(page.locator("html")).to_have_attribute("data-theme", "classic-light")
    expect(light).to_have_attribute("aria-pressed", "true")
    for _ in range(50):                                             # saved at once, no SAVE CONFIG
        if config.load_config()["ui_theme"] == "classic-light":
            break
        page.wait_for_timeout(100)
    assert config.load_config()["ui_theme"] == "classic-light"
    assert page.evaluate("localStorage.getItem('mellow-theme')") == "classic-light"
    page.wait_for_timeout(500)
    # Same page, other colours: every element where it was, at its size
    assert page.evaluate(_LAYOUT_JS) == classic_layout
    assert page.evaluate("getComputedStyle(document.body).backgroundColor") != "rgb(7, 9, 15)"

    page.reload()                                                   # kept across a restart
    page.locator(".nav-item").first.wait_for()
    expect(page.locator("html")).to_have_attribute("data-theme", "classic-light")
    page.locator(".nav-item", has_text=re.compile("config", re.I)).first.click()
    dark.click()
    expect(page.locator("html")).to_have_attribute("data-theme", "classic")
    expect(dark).to_have_attribute("aria-pressed", "true")
    for _ in range(50):
        if config.load_config()["ui_theme"] == "classic":
            break
        page.wait_for_timeout(100)
    page.mouse.move(0, 0)                                           # no hover left on the card
    page.wait_for_timeout(500)
    assert page.evaluate(_SNAPSHOT_JS) == classic                   # back to Classic, no trace left


def test_a_download_folder_picked_in_config_shows_in_the_status_bar_at_once(page, app_url, tmp_path):
    """BROWSE saved the new folder but the App kept the old one: the status bar's OUT
    (and the Feed's default folder) showed it until the next launch."""
    picked = str(tmp_path / "Picked Folder")
    page.route("**/api/browse-folder", lambda r: r.fulfill(
        status=200, content_type="application/json", body=json.dumps({"path": picked})))
    page.locator(".nav-item").first.wait_for()
    page.locator(".nav-item", has_text=re.compile("config", re.I)).first.click()
    page.locator(".settings-row", has_text="Download Path").get_by_role("button", name="BROWSE", exact=True).click()
    expect(page.locator(".statusbar .sb-path")).to_have_attribute("title", picked)
    assert _get(app_url, "/api/config")["output_dir"] == picked


def test_the_status_bar_is_one_quiet_line_idle_and_the_live_strip_while_downloading(page, downloads):
    """Idle: the download folder (short, the whole path on hover, a click opens it), the disk, the
    system marks. Downloading: what, the speed, the ETA, a progress line; OUT follows the job's folder."""
    from pathlib import Path

    from mellow import server
    bar = page.locator(".statusbar")
    out = bar.locator(".sb-out")
    expect(out).to_have_attribute("title", str(downloads))
    expect(out.locator(".sb-val")).to_have_text("…/" + "/".join(Path(downloads).parts[-2:]))
    expect(bar.locator(".sb-link")).to_contain_text("IDLE")
    expect(bar.locator(".sb-disk")).to_be_visible()
    expect(bar.locator(".sb-sys")).to_be_visible()
    opened = []
    page.route("**/api/open-folder", lambda r: (opened.append(r.request.post_data_json),
               r.fulfill(status=200, content_type="application/json", body='{"ok": true}')))
    out.click()
    for _ in range(50):
        if opened:
            break
        page.wait_for_timeout(100)
    assert opened == [{"path": str(downloads)}]

    # A download sent elsewhere with SAVE TO
    elsewhere = str(downloads.parent / "Music" / "Lo-fi")
    job = {"job_id": "sb1", "job_type": "feed", "job_label": "x", "job_folder": elsewhere}
    server._push_progress({"status": "starting", **job})
    for pct in (12, 42):
        server._push_progress({"status": "downloading", "pct": pct, "speed": 3_000_000, "eta": 75,
                               "current_item_title": "Aruarian Dance", **job})
    expect(bar.locator(".sb-link")).to_contain_text("RECEIVING")
    expect(bar.locator(".sb-title")).to_have_text("Aruarian Dance")
    expect(bar.locator(".sb-eta")).to_contain_text("1:15")
    expect(bar.locator(".sb-speed")).to_contain_text("2.9")
    expect(bar.locator(".sb-spark polyline")).to_have_count(1)
    expect(bar.locator(".sb-prog")).to_have_attribute("style", re.compile(r"--p:\s*42"))
    expect(out).to_have_attribute("title", elsewhere)
    expect(out).to_have_class(re.compile(r"\bjob\b"))
    expect(bar.locator(".sb-disk")).to_have_count(0)          # static facts leave the room
    expect(bar.locator(".sb-sys")).to_have_count(0)

    server._push_progress({"status": "complete", "title": "Aruarian Dance", **job})
    expect(bar.locator(".sb-link")).to_contain_text("IDLE")
    expect(bar.locator(".sb-prog")).to_have_count(0)
    expect(out).to_have_attribute("title", str(downloads))


def test_a_newer_ytdlp_stays_offered_in_the_status_bar(page):
    updates = []
    page.route("**/api/check-ytdlp-update", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"installed": "2026.11.23", "latest": "2026.12.01", "current": "2026.11.23", "update_available": True})))
    page.route("**/api/update-ytdlp", lambda r: (updates.append(1), r.fulfill(
        status=200, content_type="application/json", body='{"status": "updating"}')))
    page.evaluate("localStorage.removeItem('mellow_ytdlp_check_ts')")   # the once-a-day check is due
    page.reload()
    offer = page.locator(".statusbar .sb-update", has_text="YT-DLP 2026.12.01")
    expect(offer).to_be_visible()
    offer.click()
    expect(offer).to_have_count(0)
    assert updates == [1]
