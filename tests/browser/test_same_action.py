"""#142: the same action gives the same result wherever its button is: a file that is gone, a delete."""
import re

import pytest
from playwright.sync_api import expect

from mellow import config

pytestmark = pytest.mark.browser


def _songs(folder, *names, size=200_000):
    folder.mkdir(parents=True, exist_ok=True)
    for name in names:
        (folder / name).write_bytes(b"\0" * size)


def _open_vault(page):
    page.reload()
    page.locator(".nav-item").first.wait_for()
    page.keyboard.press("3")


def test_opening_a_file_that_is_gone_says_so(page, downloads):
    _songs(downloads / "Mix", "One.mp3", "Two.mp3")
    _open_vault(page)
    page.get_by_text("Mix", exact=True).first.click()
    files = page.locator("[data-select-key]")
    expect(files).to_have_count(2)
    (downloads / "Mix" / "One.mp3").unlink()
    files.filter(has_text="One").click()
    expect(page.locator(".notif")).to_contain_text("File not found")


def test_a_cleanup_candidate_is_deleted_only_after_asking(page, downloads):
    mix = downloads / "Mix"
    _songs(mix, "One.mp3", "Two.mp3")
    config.update_config(lambda c: c.update(vault_budgets={str(mix): 250_000}))
    _open_vault(page)
    page.locator(".vfc-menu-btn").first.click()
    page.locator(".vfc-menu-item", has_text=re.compile("stats", re.I)).click()
    page.get_by_role("button", name="VIEW CLEANUP CANDIDATES").click()
    first = page.locator(".modal-box .btn-danger", has_text="✕").first
    first.click()
    ask = page.locator(".modal-box", has_text="CONFIRM DELETE")
    expect(ask).to_have_count(1)
    assert len(list(mix.glob("*.mp3"))) == 2                 # it was gone at the first click
    page.keyboard.press("Escape")                             # closes the question, not the stats behind it
    expect(ask).to_have_count(0)
    expect(first).to_be_visible()
    first.click()
    ask.get_by_role("button", name="DELETE PERMANENTLY").click()
    expect(ask).to_have_count(0)
    expect(page.locator(".notif")).to_contain_text("Deleted")
    assert len(list(mix.glob("*.mp3"))) == 1


def test_a_folders_card_counts_again_after_a_delete_inside_it(page, downloads):
    _songs(downloads / "Mix", "One.mp3", "Two.mp3", "Three.mp3")
    _open_vault(page)
    card = page.locator(".vfc-bottom", has_text="Mix").first
    expect(card).to_contain_text("3 MEDIA")
    page.get_by_text("Mix", exact=True).first.click()
    files = page.locator("[data-select-key]")
    expect(files).to_have_count(3)
    files.filter(has_text="Three").hover()
    files.filter(has_text="Three").locator(".lib-menu").click()
    page.locator(".ctx-item.danger").click()
    page.get_by_role("button", name="DELETE PERMANENTLY").click()
    expect(files).to_have_count(2)
    page.locator(".vbc-root").click()
    expect(card).to_contain_text("2 MEDIA")
