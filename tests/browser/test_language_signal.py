"""#129 part 3: the Signal API page in French. Every section open (a query's result, the schema, the
API reference, a saved webhook, the live event stream), first in English, then in French after
Config's picker. The preset names are translated in the page's hook, so every theme's view gets them.

With MELLOW_SHOTS=<folder>, the page is saved there in each language (the PR's pictures; the English
one compared with main's build for a pixel-identical page)."""
import json
import os
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser
SHOTS = os.environ.get("MELLOW_SHOTS")
TALL = {"width": 1280, "height": 1900}
# A query's answer that is the same at every run (its time, a NULL, a big number)
RESULT = {"columns": ["uploader", "downloads", "total_bytes"], "row_count": 2, "time_ms": 4,
          "rows": [["Nobody Real", 12, 1234567890], [None, 3, 4096]]}


def _open_everything(page):
    page.locator(".nav-item").nth(4).click()                     # SIGNAL
    page.locator(".preset-item").first.wait_for()
    page.locator(".query-footer .btn-primary").click()
    expect(page.locator(".data-table")).to_be_visible()
    for tour in ("signal-schema", "signal-api", "signal-webhooks", "signal-events"):
        if page.locator(f"[data-tour={tour}] > *").count() == 1:     # closed: only its toggle
            page.locator(f"[data-tour={tour}] .opts-adv-toggle").click()
    # The base URL names this run's port: the same address in every picture
    page.evaluate("""() => document.querySelectorAll('[data-tour=signal-api] span').forEach(s => {
        if (s.textContent === location.origin) s.textContent = 'http://127.0.0.1:5000'; })""")


def _shoot(page, lang):
    if SHOTS:
        page.mouse.move(0, 0)
        page.locator(".content.active").screenshot(path=f"{SHOTS}/signal-{lang}.png", animations="disabled")


def test_the_signal_page_reads_in_french(page, app_url, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(webhooks={"complete": ["https://hooks.example.com/done"], "error": []}))
    page.set_viewport_size(TALL)
    page.route("**/api/analytics/query", lambda r: r.fulfill(status=200, content_type="application/json",
                                                             body=json.dumps(RESULT)))
    page.route("**/api/webhooks", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(
        {"complete": ["https://hooks.example.com/done"], "error": []})) if r.request.method == "GET" else r.continue_())
    page.reload()
    page.locator(".nav-item").first.wait_for()

    _open_everything(page)
    content = page.locator(".content.active")
    expect(page.locator(".query-time")).to_have_text("2 rows · 4ms")
    expect(page.locator(".preset-item").first).to_have_text("Most downloaded channels")
    expect(content).to_contain_text("ON COMPLETE")
    expect(content).to_contain_text("Waiting for events...")
    _shoot(page, "en")

    page.locator(".nav-item", has_text="CONFIG").click()
    picker = page.get_by_role("combobox", name=re.compile("Language|Langue"))
    picker.scroll_into_view_if_needed()
    picker.select_option("fr")
    expect(page.get_by_text("Langue", exact=True)).to_be_visible()
    _open_everything(page)
    expect(page.locator(".vtitle")).to_have_text("SIGNAL API")
    expect(page.locator(".query-time")).to_have_text("2 lignes · 4 ms")
    expect(page.locator(".preset-item").first).to_have_text("Chaînes les plus téléchargées")
    expect(page.get_by_role("button", name="EXÉCUTER")).to_be_visible()
    expect(content).to_contain_text("QUAND UN TÉLÉCHARGEMENT FINIT")
    expect(content).to_contain_text("Authorization: Bearer <clé>")
    expect(content).to_contain_text("En attente d'événements…")
    for english in ("QUICK QUERIES", "SCHEMA REFERENCE", "OUTBOUND WEBHOOKS", "LIVE EVENT STREAM", "rows"):
        expect(content).not_to_contain_text(english)
    _shoot(page, "fr")
