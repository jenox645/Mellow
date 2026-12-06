"""The Feed says the quality a video really gets (#147).

The owner picked 1080P for a video whose best is 720p: the Feed said 1080P,
the file was 720p. The media site's DASH videos are 160×120.
"""
from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def test_the_feed_shows_the_height_a_video_really_gets(page, media_site):
    page.get_by_placeholder(re.compile("youtube", re.I)).fill(f"{media_site}/dash/dash-one/manifest.mpd")
    page.get_by_text("ANALYZE →").click()
    page.locator(".info-actions .btn-primary").wait_for(timeout=30_000)
    page.locator("[data-tour=feed-options-btn]").click()
    page.locator(".pill", has_text=re.compile(r"^1080P$")).click()
    tag = page.locator(".info-card .tag", has_text=re.compile(r"^\d+P$")).first
    expect(tag).to_have_text("120P")
    expect(tag).to_have_attribute("title", "1080P picked: this video's best is 120p")
