"""Which segment types the SponsorBlock option cuts (Config)."""
import re
from pathlib import Path

import pytest

from mellow import config, downloader
from mellow.constants import SPONSORBLOCK_CATEGORIES, SPONSORBLOCK_REMOVE_CATEGORIES


def _cut(opts):
    warnings = []
    _, pps, _, _ = downloader._ffmpeg_format({"sponsorblock": True, **opts}, False, False, False,
                                             lambda code, message: warnings.append(code))
    return {pp["key"]: pp.get("categories") or pp.get("remove_sponsor_segments") for pp in pps
            if pp["key"] in ("SponsorBlock", "ModifyChapters")}


@pytest.mark.parametrize("chosen, cut", [
    (["intro", "filler"], ["intro", "filler"]), (None, list(SPONSORBLOCK_REMOVE_CATEGORIES)),
    (["chapter", "sponsor"], ["sponsor"])])     # one yt-dlp can't cut out never reaches it
def test_the_picked_types_are_looked_up_and_cut(chosen, cut):
    assert _cut({"sponsorblock_categories": chosen}) == {"SponsorBlock": cut, "ModifyChapters": cut}


def test_nothing_picked_cuts_nothing():
    assert _cut({"sponsorblock_categories": []}) == {}


def test_config_keeps_the_choice_and_refuses_others(client):
    assert client.post("/api/config", json={"sponsorblock_categories": ["filler"]}).status_code == 200
    assert config.download_settings(config.load_config())["sponsorblock_categories"] == ["filler"]
    for bad in (["everything"], "sponsor", [1]):
        assert client.post("/api/config", json={"sponsorblock_categories": bad}).status_code == 400
    assert config.load_config()["sponsorblock_categories"] == ["filler"]


def test_the_page_lists_the_same_types_and_yt_dlp_knows_them():
    from yt_dlp.postprocessor.sponsorblock import SponsorBlockPP
    js = (Path(__file__).resolve().parent.parent / "gui" / "lib" / "constants.js").read_text(encoding="utf-8")
    listed = re.search(r"SPONSORBLOCK_CATEGORIES = \[(.*?)\]", js, re.DOTALL)[1]
    assert re.findall(r"'(\w+)'", listed) == list(SPONSORBLOCK_CATEGORIES)
    assert set(SPONSORBLOCK_CATEGORIES) <= set(SponsorBlockPP.CATEGORIES)
