"""#129: Config → APPEARANCE's language picker. A pick re-renders the open app at once (no
reload), is saved in config (ui_language) and is the language of the next start; "System"
follows the browser's (the system's) language.

With MELLOW_SHOTS=<folder>, the Queue and Config pages are saved there in each language
(the PR's pictures; the English ones compared with main's build for a pixel-identical page)."""
import os
import re
import time

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")


def _queue_with_a_scheduled_job(page, downloads):
    """A download for later: the Queue's SERVER JOB QUEUE shows it (⏾ time, START NOW)."""
    from mellow import config, jobs
    config.update_config(lambda c: c.update(schedule_start="23:59"))
    jobs.manager.enqueue("https://videos.example/watch?v=later", str(downloads), {}, label="Later — a long talk",
                         not_before=jobs.next_time_of_day("23:59"))   # a fixed time: the same picture each run
    page.locator(".nav-item", has_text=re.compile("QUEUE|FILE")).first.click()


def _shoot(page, name):
    if SHOTS:
        page.mouse.move(0, 0)
        page.locator(".content.active").screenshot(path=f"{SHOTS}/{name}.png", animations="disabled")


def _pick(page, value):
    page.locator(".nav-item", has_text="CONFIG").click()
    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option(value)


def test_picking_french_changes_every_word_at_once_and_is_saved(page, app_url, downloads):
    from mellow import jobs
    from mellow.config import load_config
    _queue_with_a_scheduled_job(page, downloads)
    expect(page.locator(".vtitle")).to_have_text("QUEUE CONTROL")
    expect(page.locator(".ph", has_text="SERVER JOB QUEUE")).to_contain_text("1 QUEUED · 0 ACTIVE")
    _shoot(page, "queue-en")

    page.evaluate("window.__noReload = 1")
    _pick(page, "fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()             # the picker's own row, at once
    page.locator(".content.active").locator("[data-tour=config-appearance]").scroll_into_view_if_needed()
    _shoot(page, "config-appearance-fr")
    page.locator(".nav-item", has_text=re.compile("QUEUE|FILE")).first.click()
    expect(page.locator(".vtitle")).to_have_text("FILE D’ATTENTE")
    expect(page.locator(".ph", has_text="FILE DU SERVEUR")).to_contain_text("1 EN ATTENTE · 0 EN COURS")
    expect(page.get_by_role("button", name="▶ LANCER")).to_be_visible()
    assert page.evaluate("window.__noReload") == 1                            # the same page: no reload
    assert page.evaluate("document.documentElement.lang") == "fr"             # what a screen reader goes by (#232)
    _shoot(page, "queue-fr")
    deadline = time.monotonic() + 5
    while load_config().get("ui_language") != "fr" and time.monotonic() < deadline:
        time.sleep(0.05)
    assert load_config()["ui_language"] == "fr"

    # The next start: French from the first paint
    page.reload()
    assert page.evaluate("document.documentElement.lang") == "fr"
    page.locator(".nav-item", has_text=re.compile("QUEUE|FILE")).first.click()
    expect(page.locator(".vtitle")).to_have_text("FILE D’ATTENTE")
    jobs.manager.cancel_active()
    for job in jobs.manager.status()["jobs"]:
        if job["status"] == "queued":
            jobs.manager.cancel(job["id"])


def test_system_follows_the_browsers_language(browser, app_url, downloads):
    from mellow import config, session
    config.update_config(lambda c: c.update(ui_language="auto"))
    for locale, title in (("fr-FR", "FILE D’ATTENTE"), ("de-DE", "QUEUE CONTROL")):
        context = browser.new_context(locale=locale, viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.goto(f"{app_url}/launch?t={session.launch_token()}")
        page.locator(".nav-item").first.wait_for()
        page.locator(".nav-item", has_text=re.compile("QUEUE|FILE")).first.click()
        expect(page.locator(".vtitle")).to_have_text(title)
        page.locator(".nav-item", has_text="CONFIG").click()
        picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
        expect(picker.locator("option").first).to_have_text(
            "Système (Français)" if locale == "fr-FR" else "System (English)")
        context.close()
