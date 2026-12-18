"""The merge writes the subtitles and metadata too: one pass over the file
instead of three (#179).

yt-dlp merged the video and audio into one file, then FFmpegEmbedSubtitle
copied that whole file again to add the subtitles, and FFmpegMetadata once more
to add the title, artist, date and chapters (and moved its index to the front a
second time). _MergerPP does all of it in the merge. The files must come out
the same: ffprobe's view of them (streams, codecs, durations, tags, chapters,
subtitles) and every packet are compared with what yt-dlp's passes make.
"""
import copy
import json
import shutil
import subprocess
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yt_dlp

from mellow import config, downloader, formats

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
pytestmark = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="needs ffmpeg and ffprobe")

CHAPTERS = [{"start_time": 0.0, "end_time": 1.5, "title": "One"},
            {"start_time": 1.5, "end_time": 3.0, "title": "Two; #= \\ ü"}]


def _make(path: Path, *args: str) -> str:
    subprocess.run([FFMPEG, "-v", "error", "-y", *args, str(path)], check=True)
    return str(path)


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    """Separate video and audio files, as a DASH download leaves them, per container."""
    folder = tmp_path_factory.mktemp("streams")
    video = ["-f", "lavfi", "-i", "testsrc=size=160x120:rate=15:duration=3", "-pix_fmt", "yuv420p"]
    audio = ["-f", "lavfi", "-i", "sine=frequency=440:duration=3"]
    return {
        "mp4": (_make(folder / "v.f1.mp4", *video, "-c:v", "libx264", "-preset", "ultrafast"),
                _make(folder / "a.f2.m4a", *audio, "-c:a", "aac", "-b:a", "64k")),
        "webm": (_make(folder / "v.f1.webm", *video, "-c:v", "libvpx-vp9", "-deadline", "realtime",
                       "-b:v", "100k"),
                 _make(folder / "a.f2.webm", *audio, "-c:a", "libopus", "-b:a", "48k")),
    }


def _probe(path: str) -> dict:
    out = subprocess.run([FFPROBE, "-v", "error", "-print_format", "json", "-show_format",
                          "-show_streams", "-show_chapters", path],
                         capture_output=True, text=True, check=True, encoding="utf-8").stdout
    found = json.loads(out)
    found["format"].pop("filename")
    return found


# Figures a second remux works out again: yt-dlp's metadata pass moved an
# mkv's audio end by 18 ms (Matroska's 1 ms timestamps, rounded twice) and
# wrote an mp4 track's declared bitrate 3 b/s apart. The media (every packet)
# is the same; the one pass keeps the merge's own figures. And it re-encoded an
# mp4's subtitles (mov_text to mov_text, `-c:s mov_text`), which rewrote the
# track's style header (its font table): the one pass keeps the subtitle step's.
# In Matroska, a subtitle track embedded in the merge starts where the video
# does: ffmpeg moves every track of that run by the same amount (+23 ms here,
# so the H.264 decode times aren't negative). Embedded afterwards, into a file
# already moved, its cues came that much ahead of the picture.
DERIVED = ("duration", "bit_rate", "size", "DURATION", "a subtitle track's start")


def _packets(path: str) -> list[tuple]:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                          "packet=stream_index,pts_time,duration_time,size,flags", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True, encoding="utf-8").stdout
    return [tuple(line.split(",")) for line in out.splitlines() if line]


def _same(got_path: str, expected_path: str) -> None:
    """Two files hold the same media: every packet (its stream, size, flags and
    time, within 50 ms), and ffprobe's view of them (streams, codecs, tags,
    chapters, cover) exactly, but for the DERIVED figures (within 50 ms / 1 %)."""
    got, expected = _probe(got_path), _probe(expected_path)

    def split(found: dict) -> tuple[dict, list[float], list[float]]:
        found = copy.deepcopy(found)
        times, rates = [], []
        for part in (found["format"], *found["streams"]):
            if part.get("duration"):
                times.append(float(part.pop("duration")))
            if part.get("bit_rate"):
                rates.append(float(part.pop("bit_rate")))
            part.pop("size", None)
            if part.get("codec_name") == "mov_text":
                part.pop("extradata_size", None)
            if part.get("codec_type") == "subtitle" and part.get("start_time"):
                times.append(float(part.pop("start_time")))
                part.pop("start_pts", None)
            tag = (part.get("tags") or {}).pop("DURATION", None)
            if tag:
                h, m, sec = tag.split(":")
                times.append(int(h) * 3600 + int(m) * 60 + float(sec))
        return found, times, rates
    (a, at, ar), (b, bt, br) = split(got), split(expected)
    assert a == b
    assert len(at) == len(bt) and all(abs(x - y) <= 0.05 for x, y in zip(at, bt))
    assert len(ar) == len(br) and all(abs(x - y) <= 0.01 * y for x, y in zip(ar, br))
    # Track by track: how the tracks' packets interleave in the file isn't the media
    pa, pb = sorted(_packets(got_path), key=lambda p: p[0]), sorted(_packets(expected_path), key=lambda p: p[0])
    assert len(pa) == len(pb) and pa
    for x, y in zip(pa, pb):
        assert (x[0], x[3], x[4]) == (y[0], y[3], y[4]), (x, y)
        assert x[1] == y[1] or abs(float(x[1]) - float(y[1])) <= 0.05, (x, y)


def _info(path: Path, ext: str, files: tuple[str, str], chapters: bool) -> dict:
    return {
        "id": "abc123", "title": "Merge test — ü", "ext": ext, "filepath": str(path),
        "upload_date": "20240102", "uploader": "Somebody", "description": "line one\nline two",
        "webpage_url": "https://example.com/watch/abc123", "tags": ["a", "b"],
        **({"chapters": copy.deepcopy(CHAPTERS)} if chapters else {}),
        "requested_formats": [
            {"format_id": "1", "vcodec": "avc1", "acodec": "none", "protocol": "https",
             "filepath": files[0]},
            {"format_id": "2", "vcodec": "none", "acodec": "mp4a", "protocol": "https",
             "language": "en", "filepath": files[1]},
        ],
        "__files_to_merge": list(files),
    }


def _ydl(**params) -> yt_dlp.YoutubeDL:
    return yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "ffmpeg_location": FFMPEG, **params})


def _two_passes(info: dict, **meta) -> dict:
    """What yt-dlp does: merge, then FFmpegMetadata."""
    ydl = _ydl()
    _, info = yt_dlp.postprocessor.FFmpegMergerPP(ydl).run(info)
    _, info = yt_dlp.postprocessor.FFmpegMetadataPP(ydl, **meta).run(info)
    return info


def _one_pass(info: dict, **meta) -> dict:
    ydl = _ydl()
    step = downloader._MetadataPP(ydl, **meta)
    ydl.add_post_processor(step, when="post_process")
    _, info = downloader._MergerPP(ydl).run(info)
    assert info.get(downloader._MetadataPP.MERGED), "the merge didn't add the metadata"
    _, info = step.run(info)
    assert downloader._MetadataPP.MERGED not in info
    return info


@pytest.mark.parametrize("ext,source", [("mp4", "mp4"), ("mkv", "mp4"), ("webm", "webm"), ("mkv", "webm")])
@pytest.mark.parametrize("chapters", [True, False])
def test_one_pass_makes_the_same_file_as_two(streams, tmp_path, ext, source, chapters):
    files = streams[source]
    two = _two_passes(_info(tmp_path / f"two.{ext}", ext, files, chapters))
    one = _one_pass(_info(tmp_path / f"one.{ext}", ext, files, chapters))
    _same(one["filepath"], two["filepath"])
    got = _probe(one["filepath"])
    merged = yt_dlp.postprocessor.FFmpegMergerPP(_ydl()).run(
        _info(tmp_path / f"merge.{ext}", ext, files, False))[1]["filepath"]
    # Its times are the merge's own
    assert got["format"]["duration"] == _probe(merged)["format"]["duration"]
    Path(merged).unlink()
    assert got["format"]["tags"].get("title", got["format"]["tags"].get("TITLE")) == "Merge test — ü"
    assert [c["tags"]["title"] for c in got["chapters"]] == ([c["title"] for c in CHAPTERS] if chapters else [])
    # Nothing left beside it: no .meta chapters file, no .temp
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix != ".duckdb") == sorted([f"one.{ext}", f"two.{ext}"])


@pytest.mark.parametrize("meta", [{"add_metadata": False}, {"add_chapters": False}])
def test_chapters_or_tags_alone(streams, tmp_path, meta):
    two = _two_passes(_info(tmp_path / "two.mp4", "mp4", streams["mp4"], True), **meta)
    one = _one_pass(_info(tmp_path / "one.mp4", "mp4", streams["mp4"], True), **meta)
    _same(one["filepath"], two["filepath"])


def test_a_chapter_without_an_end_is_left_to_the_metadata_step(streams, tmp_path):
    info = _info(tmp_path / "v.mp4", "mp4", streams["mp4"], True)
    info["chapters"][-1]["end_time"] = None     # its end is the merged file's length
    ydl = _ydl()
    step = downloader._MetadataPP(ydl)
    ydl.add_post_processor(step, when="post_process")
    _, info = downloader._MergerPP(ydl).run(info)
    assert not info.get(downloader._MetadataPP.MERGED)
    _, info = step.run(info)
    assert _probe(info["filepath"])["chapters"][-1]["end_time"].startswith("3.0")


def test_without_the_metadata_step_the_merge_is_yt_dlps(streams, tmp_path):
    ydl = _ydl()
    info = _info(tmp_path / "v.mp4", "mp4", streams["mp4"], True)
    _, info = downloader._MergerPP(ydl).run(info)
    assert not info.get(downloader._MetadataPP.MERGED)
    assert "title" not in _probe(info["filepath"])["format"].get("tags", {})


def test_sponsorblock_cuts_keep_the_metadata_step_after_them(streams, tmp_path):
    ydl = _ydl()
    ydl.add_post_processor(yt_dlp.postprocessor.ModifyChaptersPP(ydl), when="post_process")
    step = downloader._MetadataPP(ydl)
    ydl.add_post_processor(step, when="post_process")
    assert step.merge_options(_info(tmp_path / "v.mp4", "mp4", streams["mp4"], True), 2) is None


def test_yt_dlp_makes_this_merger():
    import sys
    assert sys.modules["yt_dlp.YoutubeDL"].FFmpegMergerPP is downloader._MergerPP


# ── Through the downloader, from a DASH site ───────────────────────────────────

@pytest.fixture(scope="module")
def dash_site(tmp_path_factory):
    """A page with a DASH video (video and audio apart, like YouTube), its poster and subtitles."""
    folder = tmp_path_factory.mktemp("dash")
    (folder / "dash").mkdir()
    subprocess.run([
        FFMPEG, "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=4",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
        # A keyframe each second: the 1 s segments the manifest promises. Without, ffmpeg made the
        # video one segment, yt-dlp asked for the others and got 404s, which some ffmpeg/yt-dlp
        # versions (the owner's Windows, ffmpeg 7.1.1) turned into a failed download (#133)
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "15", "-sc_threshold", "0",
        "-c:a", "aac", "-b:a", "64k", "-shortest", "-map", "0:v", "-map", "1:a",
        "-f", "dash", "-seg_duration", "1", "-use_template", "1", "-use_timeline", "0",
        "-adaptation_sets", "id=0,streams=v id=1,streams=a", "manifest.mpd",
    ], check=True, cwd=folder / "dash")   # relative: on Windows the muxer wrote the segments where it ran
    _make(folder / "poster.jpg", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1:duration=1",
          "-frames:v", "1")
    (folder / "subs.vtt").write_text("WEBVTT\n\n00:00.000 --> 00:01.500\nhello\n", encoding="utf-8")
    (folder / "watch.html").write_text(
        '<html><head><title>Dash video</title></head><body><video poster="/poster.jpg">'
        '<source src="/dash/manifest.mpd" type="application/dash+xml">'
        '<track kind="subtitles" src="/subs.vtt" srclang="en"></video></body></html>', encoding="utf-8")
    missing = []

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send_error(self, code, *a, **k):
            missing.append((code, self.path))
            super().send_error(code, *a, **k)

    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/watch.html"
    server.shutdown()
    server.server_close()
    assert not missing, f"the site was asked for what it doesn't have: {missing}"


def _download(url: str, folder: Path, **opts) -> dict:
    events = []
    status = downloader.download_video(url, str(folder), {
        "mode": "video", "quality": "best", "container": "mp4",
        # The Feed's defaults: cover, metadata and chapters embedded
        **formats.toggles({}), **config.download_settings(config.load_config()), **opts}, events.append)
    assert status == "success", events
    return next(e for e in events if e["status"] == "complete")


@pytest.mark.parametrize("opts", [{}, {"embed_subs": True}, {"container": "mkv"}])
def test_a_download_comes_out_the_same(dash_site, tmp_path, monkeypatch, opts):
    """Defaults (thumbnail, metadata, chapters), with subtitles, in mkv: the
    file a download makes with the metadata in the merge is the one yt-dlp's
    two passes made, its cover and subtitles included."""
    runs = []
    real = yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessor.real_run_ffmpeg
    monkeypatch.setattr(yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessor, "real_run_ffmpeg",
                        lambda self, *a, **k: runs.append(type(self).__name__) or real(self, *a, **k))
    one = _download(dash_site, tmp_path / "one", **opts)
    one_runs, runs[:] = list(runs), []
    monkeypatch.setattr(downloader._MetadataPP, "merge_options", lambda *a: None)
    monkeypatch.setattr(downloader._EmbedSubtitlePP, "merge_options", lambda *a: None)
    two = _download(dash_site, tmp_path / "two", **opts)
    # One ffmpeg pass over the whole file fewer per step folded into the merge
    folded = ["_MetadataPP", *(["_EmbedSubtitlePP"] if opts.get("embed_subs") else [])]
    assert "_MergerPP" in one_runs and not set(folded) & set(one_runs)
    assert all(runs.count(name) == 1 for name in folded)
    assert len(one_runs) == len(runs) - len(folded)
    assert Path(one["file_path"]).name == Path(two["file_path"]).name
    _same(one["file_path"], two["file_path"])
    got = _probe(one["file_path"])
    kinds = sorted(s["codec_type"] for s in got["streams"])
    assert kinds[:2] == ["audio", "subtitle"] if opts.get("embed_subs") else kinds[0] == "audio"
    assert sorted(p.name for p in (tmp_path / "one").iterdir()) == sorted(p.name for p in (tmp_path / "two").iterdir())


# ── Subtitles ──────────────────────────────────────────────────────────────────

VTT = "WEBVTT\n\n00:00.000 --> 00:01.500\nhello ü\n\n00:01.500 --> 00:02.500\nworld\n"
SRT = "1\n00:00:00,000 --> 00:00:01,500\nhello ü\n\n2\n00:00:01,500 --> 00:00:02,500\nworld\n"
ASS = ("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize\n"
       "Style: Default,Arial,20\n\n[Events]\nFormat: Layer, Start, End, Style, Text\n"
       "Dialogue: 0,0:00:00.00,0:00:01.50,Default,hello\n")


def _with_subs(info: dict, folder: Path, name: str, subs: dict[str, str]) -> dict:
    """`info` with subtitle files written for it: {lang: ext}."""
    info["requested_subtitles"] = {}
    for lang, ext in subs.items():
        path = folder / f"{name}.{lang}.{ext}"
        path.write_text({"vtt": VTT, "srt": SRT, "ass": ASS, "json": "{}"}[ext], encoding="utf-8")
        info["requested_subtitles"][lang] = {"ext": ext, "filepath": str(path),
                                             **({"name": "English"} if lang == "en" else {})}
    return info


def _three_passes(info: dict, keep: bool = False) -> tuple[dict, list]:
    """What yt-dlp does: merge, embed the subtitles, add the metadata."""
    ydl = _ydl()
    _, info = yt_dlp.postprocessor.FFmpegMergerPP(ydl).run(info)
    gone, info = yt_dlp.postprocessor.FFmpegEmbedSubtitlePP(ydl, already_have_subtitle=keep).run(info)
    _, info = yt_dlp.postprocessor.FFmpegMetadataPP(ydl).run(info)
    return info, gone


def _subs_one_pass(info: dict, keep: bool = False, *, folded: bool = True) -> tuple[dict, list]:
    ydl = _ydl()
    subs = downloader._EmbedSubtitlePP(ydl, already_have_subtitle=keep)
    meta = downloader._MetadataPP(ydl)
    ydl.add_post_processor(subs, when="post_process")
    ydl.add_post_processor(meta, when="post_process")
    _, info = downloader._MergerPP(ydl).run(info)
    assert (downloader._EmbedSubtitlePP.MERGED in info) is folded
    gone, info = subs.run(info)
    _, info = meta.run(info)
    assert downloader._EmbedSubtitlePP.MERGED not in info
    return info, gone


@pytest.mark.parametrize("ext,source,subs", [
    ("mp4", "mp4", {"en": "vtt"}),
    ("mp4", "mp4", {"en": "srt", "de": "srt"}),        # Config's kept files are converted to .srt
    ("mkv", "mp4", {"en": "vtt", "fr": "srt"}),
    ("mkv", "webm", {"en": "ass"}),
    ("webm", "webm", {"en": "vtt", "de": "vtt"}),
])
@pytest.mark.parametrize("keep", [False, True])
def test_subtitles_in_the_merge_make_the_same_file(streams, tmp_path, ext, source, subs, keep):
    two_dir, one_dir = tmp_path / "two", tmp_path / "one"
    two_dir.mkdir()
    one_dir.mkdir()
    two, two_gone = _three_passes(_with_subs(_info(two_dir / f"v.{ext}", ext, streams[source], True),
                                             two_dir, "v", subs), keep)
    one, one_gone = _subs_one_pass(_with_subs(_info(one_dir / f"v.{ext}", ext, streams[source], True),
                                              one_dir, "v", subs), keep)
    _same(one["filepath"], two["filepath"])
    got = _probe(one["filepath"])
    found = [s for s in got["streams"] if s["codec_type"] == "subtitle"]
    assert len(found) == len(subs)
    assert [(s.get("tags") or {}).get("language") for s in found] == \
        [yt_dlp.utils.ISO639Utils.short2long(lang) for lang in subs]
    # The subtitle files go, or stay when Config keeps them, as yt-dlp's step leaves them
    assert [Path(p).name for p in one_gone] == [Path(p).name for p in two_gone]
    assert one_gone == ([] if keep else [one["requested_subtitles"][lang]["filepath"] for lang in subs])
    assert sorted(p.name for p in one_dir.iterdir()) == sorted(p.name for p in two_dir.iterdir())


@pytest.mark.parametrize("ext,source,subs", [
    ("webm", "webm", {"en": "srt"}),     # webm embeds WebVTT only: the step warns and leaves it out
    ("mp4", "mp4", {"en": "ass"}),       # the step's "expect issues" warning
    ("mp4", "mp4", {"en": "json"}),
    ("avi", "mp4", {"en": "vtt"}),       # a container that holds no subtitles
])
def test_subtitles_the_step_warns_about_are_left_to_it(streams, tmp_path, ext, source, subs):
    info = _with_subs(_info(tmp_path / f"v.{ext}", ext, streams[source], False), tmp_path, "v", subs)
    ydl = _ydl()
    step = downloader._EmbedSubtitlePP(ydl)
    ydl.add_post_processor(step, when="post_process")
    assert step.merge_options(info, 2) is None


def test_a_missing_subtitle_file_is_left_to_the_step(streams, tmp_path):
    info = _with_subs(_info(tmp_path / "v.mp4", "mp4", streams["mp4"], False), tmp_path, "v",
                      {"en": "vtt", "de": "vtt"})
    Path(info["requested_subtitles"]["de"]["filepath"]).unlink()
    one, _ = _subs_one_pass(info, folded=False)
    assert len([s for s in _probe(one["filepath"])["streams"] if s["codec_type"] == "subtitle"]) == 1


def test_subtitles_fold_with_the_metadata_left_to_its_step(streams, tmp_path):
    """SponsorBlock: the metadata waits for the cuts, the subtitles still go in the merge."""
    info = _with_subs(_info(tmp_path / "v.mp4", "mp4", streams["mp4"], True), tmp_path, "v", {"en": "vtt"})
    ydl = _ydl()
    subs = downloader._EmbedSubtitlePP(ydl)
    ydl.add_post_processor(subs, when="post_process")
    ydl.add_post_processor(yt_dlp.postprocessor.ModifyChaptersPP(ydl), when="post_process")
    ydl.add_post_processor(downloader._MetadataPP(ydl), when="post_process")
    _, info = downloader._MergerPP(ydl).run(info)
    assert downloader._EmbedSubtitlePP.MERGED in info and downloader._MetadataPP.MERGED not in info


def test_a_step_before_the_subtitles_keeps_them_apart(streams, tmp_path):
    info = _with_subs(_info(tmp_path / "v.mp4", "mp4", streams["mp4"], False), tmp_path, "v", {"en": "vtt"})
    ydl = _ydl()
    ydl.add_post_processor(yt_dlp.postprocessor.FFmpegFixupM4aPP(ydl), when="post_process")
    step = downloader._EmbedSubtitlePP(ydl)
    ydl.add_post_processor(step, when="post_process")
    assert step.merge_options(info, 2) is None


def test_a_merge_that_fails_with_the_subtitles_merges_alone(streams, tmp_path):
    """A subtitle ffmpeg can't open: the merge is made without it, and the
    subtitle step then fails on its own, as it did before (the merged file is there)."""
    info = _with_subs(_info(tmp_path / "v.mp4", "mp4", streams["mp4"], True), tmp_path, "v", {"en": "vtt"})
    sub = Path(info["requested_subtitles"]["en"]["filepath"])
    sub.unlink()
    sub.mkdir()     # there, but no file ffmpeg can read
    ydl = _ydl()
    subs = downloader._EmbedSubtitlePP(ydl)
    ydl.add_post_processor(subs, when="post_process")
    ydl.add_post_processor(downloader._MetadataPP(ydl), when="post_process")
    _, info = downloader._MergerPP(ydl).run(info)
    assert downloader._EmbedSubtitlePP.MERGED not in info and downloader._MetadataPP.MERGED not in info
    assert [s["codec_type"] for s in _probe(info["filepath"])["streams"]] == ["video", "audio"]
    with pytest.raises(yt_dlp.utils.PostProcessingError):
        subs.run(info)
    # Nothing half-written left beside it
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix != ".duckdb") == ["v.en.vtt", "v.mp4"]
