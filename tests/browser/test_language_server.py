"""#129: what the server says, in French: a failed download with its reason and fix, a refused request,
a warning, the Vault's report and the Queue's jobs. The server itself keeps answering in English."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


@pytest.fixture
def french(page, downloads):
    from mellow import config
    config.update_config(lambda c: c.update(ui_language="fr"))
    page.evaluate("localStorage.setItem('mellow-language', 'fr')")
    page.reload()
    page.locator(".nav-item").first.wait_for()
    page.wait_for_timeout(300)           # the event stream
    return page


def test_a_failed_download_says_why_in_french(french, app_url, downloads):
    from mellow import server
    from mellow.errors import annotate
    page, toast = french, french.locator(".notif")
    server._push_progress(annotate({"status": "error", "job_id": "e1", "url": "https://example.com/1",
                                    "message": "ERROR: [youtube] abc: Private video. Sign in if you've been granted access"}))
    expect(toast).to_contain_text("Vidéo privée")
    server._push_progress(annotate({"status": "error", "job_id": "e2", "message": "ERROR: HTTP Error 403: Forbidden"}))
    expect(toast).to_contain_text("Le site a refusé le téléchargement (HTTP 403)")
    expect(toast.get_by_role("button")).to_have_text("METTRE À JOUR YT-DLP")
    server._push_progress({"status": "warning", "code": "sponsorblock_skipped", "message":
                           "SponsorBlock was skipped: it can't be combined with a clip start/end time or chosen chapters."})
    expect(toast).to_contain_text("SponsorBlock a été laissé de côté")
    page.keyboard.press("2")
    page.locator(".content.active").get_by_text("ÉCHECS (2)", exact=True).click()
    expect(page.locator(".content.active")).to_contain_text("Vidéo privée — Seuls la personne")

    # A real refusal, by the real server and yt-dlp: a page with no video in it
    page.keyboard.press("1")
    page.locator(".url-input").fill(app_url + "/nothing-here")
    page.locator(".url-row .btn-primary").click()
    expect(toast).to_contain_text("Ce lien n’est pas pris en charge", timeout=20_000)


def test_a_refused_request_and_the_vaults_report_are_french(french, downloads):
    from mellow import analytics
    page = french
    (downloads / "Lofi").mkdir()
    (downloads / "Lofi" / "Song.mp3").write_bytes(b"\0" * 300_000)
    analytics.record_sync_report(str(downloads / "Lofi"), "error", {
        "added": [], "filtered": [], "archived": 0,
        "failed": [{"message": "raw", "url": "https://example.com/1", "title": "Age-restricted video",
                    "hint": "It needs cookies from a logged-in browser: Config → Authentication."}]}, 3, error="Nothing could be downloaded from this URL")
    page.keyboard.press("3")
    page.get_by_role("button", name="↻ ACTUALISER").click()
    page.get_by_text("Lofi", exact=True).first.click()
    report = page.locator("[data-tour=vault-report]")
    report.get_by_text("DÉTAILS").click()
    expect(report).to_contain_text("Rien n’a pu être téléchargé depuis ce lien")
    expect(report).to_contain_text("Vidéo avec limite d’âge — Il faut les cookies d’un navigateur connecté")

    said = page.evaluate("""() => fetch('/api/vault/file', { method: 'DELETE', body: '{"path": "/no/such.mp3"}', headers: {
        'Content-Type': 'application/json', 'X-Mellow-Token': sessionStorage.getItem('mellow-token') } }).then(r => r.json())""")
    assert said["error"] == "File not found"          # the API's own words don't change with the window's language
