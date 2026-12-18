"""Garbage in (#147): every route answers nonsense with a JSON error, never a crash,
and nothing it saves can break the pages that read it afterwards."""
import inspect
import json
import re
import sys
from unittest.mock import patch

import pytest

from mellow import analytics, config, server

# Installs and updates reach the network; the streams never end
_NOT_FUZZED = {"/api/app-update/install", "/api/update-ytdlp", "/api/ffmpeg/install",
               "/api/progress", "/api/v1/events"}
_VALUES = [None, 1, -1, 1.5e308, True, "", "x" * 5000, "../../../../etc/passwd",
           "‮\U0001F600\x00", [], {}, [1, "a"], {"a": 1}]
_BODIES = [[], "text", 5, None, [{"url": "https://example.com"}]]


def _routes():
    for rule in server.app.url_map.iter_rules():
        url = re.sub(r"<(?:[^:>]+:)?([^>]+)>", "x", rule.rule)
        if rule.endpoint == "static" or url in _NOT_FUZZED:
            continue
        for method in sorted(rule.methods - {"HEAD", "OPTIONS"}):
            yield method, url, rule.endpoint


def _fields(endpoint: str) -> list[str]:
    """The body or query fields a route reads (from its source: a new route is fuzzed too)."""
    src = inspect.getsource(server.app.view_functions[endpoint])
    return sorted(set(re.findall(r'(?:data|args|request\.args)\.get\(\s*"([a-z_0-9]+)"', src))
                  | set(re.findall(r'_text\(\s*data,\s*"([a-z_0-9]+)"', src))
                  | set(re.findall(r'data\["([a-z_0-9]+)"\]', src)))


@pytest.fixture
def harmless():
    """Nothing the routes do reaches the desktop, the network or a real download."""
    with patch("mellow.desktop.show_in_folder"), patch("mellow.desktop.open_file"), \
         patch("mellow.desktop.open_url"), \
         patch("mellow.desktop.ask_open_file", return_value=""), \
         patch("mellow.desktop.ask_folder", return_value=""), \
         patch("mellow.desktop.clipboard_text", return_value=""), \
         patch("mellow.vault.launch_playlist", return_value={"status": "ok"}), \
         patch("mellow.downloader.download_video", return_value="success"), \
         patch("mellow.downloader.get_video_info", side_effect=Exception("offline")), \
         patch("mellow.downloader.search", side_effect=Exception("offline")):
        yield
        from mellow import jobs
        jobs.manager.wait_idle(timeout=5)


@pytest.mark.parametrize("method, url, endpoint", list(_routes()))
def test_every_route_answers_garbage_with_a_json_error(client, harmless, method, url, endpoint):
    """Wrong types, huge strings, NUL bytes, path tricks: an answer, never a crash.
    A crash used to reach the UI as Flask's HTML page ("INTERNAL SERVER ERROR")."""
    cases = []
    if method == "GET":
        cases = [("query", {k: v}) for k in _fields(endpoint)
                 for v in ["", "x" * 5000, "../../etc/passwd", "-1", "nan", "\x00"]] + [("query", {})]
    else:
        cases = [("body", b) for b in _BODIES] + [("body", {k: v}) for k in _fields(endpoint) for v in _VALUES]
    for kind, payload in cases:
        if kind == "query":
            r = client.get(url, query_string=payload)
        else:
            r = client.open(url, method=method, data=json.dumps(payload), content_type="application/json")
        if endpoint in server.BROWSER_LOADED_ENDPOINTS:   # an <img>/<video> source: no body to read
            assert r.status_code < 500, (method, url, payload, r.status_code)
        elif r.status_code >= 400 and url.startswith("/api/"):
            body = r.get_json(silent=True)
            assert isinstance(body, dict) and body.get("error"), (method, url, payload, r.status_code)
            assert "Unexpected error" not in body["error"], (method, url, payload, body)


@pytest.mark.parametrize("body", [[], "text", 5, [{"url": "https://example.com"}]])
def test_a_body_that_isnt_an_object_is_refused(client, body):
    r = client.post("/api/download", data=json.dumps(body), content_type="application/json")
    assert r.status_code == 400
    assert r.get_json()["error"] == "Send a JSON object"


def test_a_body_that_isnt_json_is_refused(client):
    r = client.post("/api/download", data="{url: nope", content_type="application/json")
    assert (r.status_code, r.get_json()["error"]) == (400, "The request body isn't valid JSON")


@pytest.mark.parametrize("url, path", [("/api/vault/folder", "x" * 5000), ("/api/vault", "a\x00b")])
def test_a_path_no_system_can_open_is_a_400(client, url, path):
    r = client.get(url, query_string={"path": path})
    if sys.platform == "win32" and r.status_code == 200:
        # Windows reports a name this long as not found: an empty folder, as a missing one is
        assert r.get_json()["files"] == []
        return
    assert (r.status_code, r.get_json()["error"]) == (400, "Not a usable path")


def test_an_unexpected_failure_is_json_and_logged(client, caplog):
    with patch("mellow.server.load_config", side_effect=RuntimeError("disk on fire")), \
         caplog.at_level("ERROR", logger="mellow.server"):
        r = client.get("/api/config")
    assert r.status_code == 500
    assert r.get_json()["error"] == "Unexpected error (RuntimeError): disk on fire"
    assert "GET /api/config failed" in caplog.text and "Traceback" in caplog.text


# ── Config: what's saved can't break the pages that read it ──────────────────

_PAGES = ["/api/config", "/api/vault", "/api/stats", "/api/system", "/api/library", "/api/queue/status",
          "/api/history", "/api/vault/playlists?path=/tmp"]


_GONE = object()


@pytest.mark.parametrize("key, value, repaired", [
    ("vault_playlists", [], _GONE), ("vault_playlists", "x", _GONE), ("vault_hidden", "x", _GONE),
    ("vault_sync_formats", [1], _GONE), ("watched_folders", {"a": 1}, _GONE),
    ("watched_folders", [1, "a"], ["a"]), ("output_dir", 5, config._DEFAULTS["output_dir"]),
    ("output_dir", None, config._DEFAULTS["output_dir"]), ("download_workers", "lots", 1),
    ("keep_awake", "yes", True),
])
def test_a_wrong_typed_saved_setting_is_repaired_on_load(client, key, value, repaired):
    """A hand edit or another program left a setting as the wrong type: the Vault and
    Stats pages failed on every load until the file was fixed by hand."""
    config.CONFIG_PATH.write_text(json.dumps({key: value, "proxy": "http://kept:1"}), encoding="utf-8")
    for page in _PAGES:
        assert client.get(page).status_code == 200, page
    cfg = config.load_config()
    assert cfg["proxy"] == "http://kept:1"        # the rest of the file stays
    assert cfg.get(key, _GONE) == repaired


def test_folder_lists_keep_only_text(client):
    config.CONFIG_PATH.write_text(json.dumps({"watched_folders": [1, "/music", None, {"a": 1}],
                                              "recent_output_dirs": ["/a", 2]}), encoding="utf-8")
    cfg = config.load_config()
    assert cfg["watched_folders"] == ["/music"] and cfg["recent_output_dirs"] == ["/a"]


def test_whole_numbers_written_as_text_still_count():
    config.CONFIG_PATH.write_text(json.dumps({"download_workers": "3", "retries": 2.0, "api_port": 1.5}), encoding="utf-8")
    cfg = config.load_config()
    assert (cfg["download_workers"], cfg["retries"], cfg["api_port"]) == (3, 2, 0)


def test_saving_a_wrong_type_is_refused(client):
    before = config.load_config()
    r = client.post("/api/config", json={"output_dir": 5, "keep_awake": "no", "proxy": "http://p:1"})
    assert r.status_code == 400
    assert r.get_json()["error"] == "Wrong type for keep_awake, output_dir"
    assert config.load_config() == before          # nothing of it saved
    # What the Config page sends still saves
    assert client.post("/api/config", json={"download_workers": 2, "keep_awake": False,
                                            "output_dir": "/x"}).status_code == 200


# ── History: only what was asked for is deleted ──────────────────────────────

def _history(n: int) -> None:
    for i in range(n):
        analytics.record_download({"url": f"https://example.com/{i}", "title": f"v{i}", "platform": "Other"})


@pytest.mark.parametrize("body", [{"all": "no"}, {"all": 1}, {"older_than_days": 0},
                                  {"older_than_days": -1}, {"older_than_days": "7"},
                                  {"older_than_days": 10 ** 9}, {"ids": "12"}, {"ids": [True]}])
def test_history_delete_takes_only_what_it_says(client, body):
    """"all": "no" deleted everything, and so did 0 or a negative number of days."""
    _history(3)
    r = client.delete("/api/history", json=body)
    assert r.status_code in (200, 400)
    assert len(client.get("/api/history").get_json()) == 3


def test_history_delete_still_works(client):
    _history(3)
    rows = client.get("/api/history").get_json()
    assert client.delete("/api/history", json={"ids": [rows[0]["id"]]}).get_json()["deleted"] == 1
    assert client.delete("/api/history", json={"older_than_days": 1}).get_json()["deleted"] == 0
    assert client.delete("/api/history", json={"all": True}).get_json()["deleted"] == 2
