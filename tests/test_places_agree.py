"""Places that must say the same: what a download can be saved as and what the
Vault knows, what a folder's sync does and what its dialog shows."""
import pytest
from yt_dlp.utils import MEDIA_EXTENSIONS

from mellow import config, constants, vault

YTDLP_VIDEO = {f".{e}" for e in (*MEDIA_EXTENSIONS.common_video, *MEDIA_EXTENSIONS.video)}
YTDLP_AUDIO = {f".{e}" for e in (*MEDIA_EXTENSIONS.common_audio, *MEDIA_EXTENSIONS.audio)}


def test_the_vault_knows_every_kind_of_file_a_download_can_be_saved_as():
    """A site's own .m4v, .mpg or .ogv is kept as it is: it was saved, written in
    the history, and then in no folder of the Vault."""
    assert YTDLP_VIDEO | YTDLP_AUDIO <= constants.MEDIA_EXTS
    # yt-dlp has .asf among the audio files; it is .wmv's container, so a video here
    assert YTDLP_VIDEO <= constants.VIDEO_EXTS
    assert YTDLP_AUDIO - YTDLP_VIDEO - {".asf"} <= constants.AUDIO_EXTS


def test_every_kind_of_file_listed_can_be_streamed_as_what_it_is():
    assert set(constants.MEDIA_MIME) == constants.MEDIA_EXTS
    for ext, mime in constants.MEDIA_MIME.items():
        assert mime.split("/")[0] == ("video" if ext in constants.VIDEO_EXTS else "audio"), ext


def test_the_download_archive_keeps_an_m4v_the_folder_has(tmp_path):
    (tmp_path / "Clip [dQw4w9WgXcQ].m4v").write_bytes(b"x")
    vault.generate_archive(str(tmp_path), prune=True)
    assert "dQw4w9WgXcQ" in (tmp_path / vault.ARCHIVE_NAME).read_text()


FORMAT = ("sync_audio", "quality", "container", "audio_format", "audio_quality")


@pytest.mark.parametrize("files", [[], ["a.mp3", "b.mp3"], ["a.webm"]], ids=["empty", "mp3", "webm"])
def test_the_sync_dialog_gets_the_format_a_sync_really_uses(client, tmp_path, files):
    folder = tmp_path / "Mix"
    folder.mkdir()
    for name in files:
        (folder / name).write_bytes(b"x")
    config.update_config(lambda c: c.update(
        default_quality="720p", default_container="mkv", default_audio_format="flac", default_audio_quality="192"))
    shown = client.get("/api/vault/playlists", query_string={"path": str(folder)}).get_json()["sync_format"]
    used = vault.build_sync_opts({}, None, config.load_config(), str(folder))
    assert {k: shown.get(k) for k in FORMAT} == {k: used[k] for k in FORMAT}
    assert shown["quality"] == "720p"
