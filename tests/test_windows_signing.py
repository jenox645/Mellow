"""scripts/windows_signing.py and where release.yml uses it (docs/WINDOWS_SIGNING.md)."""
import base64
import importlib.util
import io
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("windows_signing", ROOT / "scripts" / "windows_signing.py")
signing = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(signing)

THUMB = "AB" * 20
SHA1_KEY = base64.b32encode(b"12345678901234567890").decode()
SHA256_KEY = base64.b32encode(b"12345678901234567890123456789012").decode().rstrip("=")
URI = f"otpauth://totp/SimplySign:someone?secret={SHA1_KEY}&issuer=SimplySign"


@pytest.mark.parametrize("now, sha1, sha256", [       # RFC 6238, appendix B
    (59, "94287082", "46119246"),
    (1111111109, "07081804", "68084774"),
    (20000000000, "65353130", "77737706"),
])
def test_the_one_time_code_is_the_standard_one(now, sha1, sha256):
    assert signing.one_time_code(f"{URI}&digits=8", now)[0] == sha1
    uri = f"otpauth://totp/x?secret={SHA256_KEY.lower()}&algorithm=SHA256&digits=8&period=30"
    assert signing.one_time_code(uri, now)[0] == sha256


def test_a_code_defaults_to_six_digits_and_says_how_long_it_lasts():
    assert signing.one_time_code(URI, 59) == ("287082", 1)


@pytest.mark.parametrize("uri", ["", "https://example.com", "otpauth://hotp/x?secret=AAAA", "otpauth://totp/x",
                                 "otpauth://totp/x?secret=SECRET-1890", "otpauth://totp/x?secret=AAAA&algorithm=MD5"])
def test_a_wrong_otpauth_link_is_refused_without_showing_it(uri):
    with pytest.raises(SystemExit) as stop:
        signing.one_time_code(uri, 0)
    assert "CERTUM_OTP_URI" in str(stop.value) and "1890" not in str(stop.value)


def test_signtool_is_asked_for_our_certificate_and_a_timestamp(tmp_path, monkeypatch):
    exe = tmp_path / "MellowDLP.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setenv(signing.THUMBPRINT_ENV, THUMB.lower())
    monkeypatch.setattr(signing, "find_signtool", lambda: "signtool")
    monkeypatch.setattr(signing.time, "sleep", lambda s: None)
    codes, ran = [1, 0], []

    class Done:
        def __init__(self, code):
            self.returncode = code
    monkeypatch.setattr(signing.subprocess, "run", lambda cmd, **kw: ran.append(cmd) or Done(codes.pop(0)))
    signing.sign([str(exe)])
    assert len(ran) == 2                                # the timestamp server hiccuped once
    command = ran[0]
    assert command[command.index("/sha1") + 1] == THUMB and command[command.index("/tr") + 1] == signing.TIMESTAMP_URL
    assert command[-1] == str(exe)
    codes[:] = [1] * signing.SIGN_TRIES
    with pytest.raises(SystemExit):
        signing.sign([str(exe)])


def test_nothing_is_signed_without_a_file_or_a_thumbprint(tmp_path, monkeypatch):
    with pytest.raises(SystemExit):
        signing.sign([])
    with pytest.raises(SystemExit):
        signing.sign([str(tmp_path / "gone.exe")])
    monkeypatch.setenv(signing.THUMBPRINT_ENV, "not a thumbprint")
    with pytest.raises(SystemExit):
        signing.thumbprint()


@pytest.mark.parametrize("change, wrong", [
    ({}, None),
    ({"status": "NotSigned"}, "NotSigned"),
    ({"status": "HashMismatch"}, "HashMismatch"),
    ({"thumbprint": "CD" * 20}, "another certificate"),
    ({"timestamped": False}, "timestamp"),
])
def test_what_counts_as_signed(change, wrong):
    found = {"status": "Valid", "thumbprint": THUMB, "subject": "CN=x", "timestamped": True, **change}
    said = signing.problem(found, THUMB)
    assert said is None if wrong is None else wrong in said


def test_another_simplysign_installer_is_never_started(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(signing.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"something else"))
    monkeypatch.setattr(signing.subprocess, "run", lambda *a, **k: pytest.fail("ran an unknown installer"))
    with pytest.raises(SystemExit, match="not installed"):
        signing.install_simplysign()


def test_the_login_never_uses_a_code_twice_nor_prints_the_secrets(monkeypatch, capsys):
    clock = [1000.0]
    monkeypatch.setenv("CERTUM_USER", "someone@example.com")
    monkeypatch.setenv("CERTUM_OTP_URI", URI)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(signing, "install_simplysign", lambda: Path("SimplySignDesktop.exe"))
    monkeypatch.setattr(signing, "card_certificates", lambda: [])
    monkeypatch.setattr(signing, "LOGIN_WAIT_SECS", 5)
    monkeypatch.setattr(signing.time, "time", lambda: clock[0])
    monkeypatch.setattr(signing.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(signing.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(signing.subprocess, "run", lambda *a, **k: None)
    started = []

    class App:
        pid = 1

        def __init__(self, command):
            started.append(command)
    monkeypatch.setattr(signing.subprocess, "Popen", App)
    with pytest.raises(SystemExit, match="nothing was signed"):
        signing.login()
    codes = [c[-1] for c in started]
    assert len(codes) == signing.LOGIN_TRIES == len(set(codes))
    assert started[0][1:3] == ["/autologin", "someone@example.com"]
    said = capsys.readouterr().out
    assert SHA1_KEY not in said and "someone@example.com" not in said and not any(c in said for c in codes)


def test_a_throwaway_certificate_is_only_for_ci(monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(signing.subprocess, "run", lambda *a, **k: pytest.fail("touched this computer's certificates"))
    with pytest.raises(SystemExit):
        signing.test_certificate()


# ── release.yml ───────────────────────────────────────────────────────────────

WORKFLOW = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def _jobs() -> dict[str, str]:
    body = WORKFLOW.split("\njobs:\n", 1)[1]
    parts = re.split(r"^  ([a-z][a-z-]*):\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def test_certums_login_reaches_one_step_of_the_two_signing_jobs_only():
    using = {name: text for name, text in _jobs().items() if "secrets.CERTUM_" in text}
    assert set(using) == {"windows", "windows-tauri"}
    for text in using.values():
        assert "signing == 'certum' && 'windows-signing'" in text.split("steps:")[0]
        steps = [s for s in re.split(r"^      - ", text, flags=re.M) if "secrets.CERTUM_" in s]
        assert len(steps) == 1
        assert "if: needs.version.outputs.signing == 'certum'" in steps[0]
        assert "windows_signing.py login" in steps[0]


def test_files_are_signed_before_they_are_checked_and_uploaded():
    for name in ("windows", "windows-tauri"):
        text = _jobs()[name]
        places = [text.index(part) for part in ("windows_signing.py login", "run: python build_setup.py",
                                                "windows_signing.py check", "actions/upload-artifact")]
        assert places == sorted(places)


def test_a_release_is_only_signed_once_the_owner_turned_it_on():
    step = _jobs()["version"].split("id: signing", 1)[1]
    assert "${{ vars.WINDOWS_SIGNING }}" in step
    assert '[[ "$SWITCH" == certum ]] && with=certum || with=none' in step
    assert '"$GITHUB_REF" == refs/heads/main' in step       # a rehearsal elsewhere gets no real certificate


def test_the_installer_signs_itself_only_when_asked():
    iss = (ROOT / "packaging" / "installer.iss").read_text(encoding="utf-8")
    block = iss.split("#ifdef Sign", 1)[1].split("#endif", 1)[0]
    assert "SignTool=mellow" in block and "SignedUninstaller=yes" in block
    assert iss.count("SignTool=") == 1


def test_the_app_installers_plugin_folders_are_added_before_any_plugin_is_used():
    """makensis refuses a signed build that adds System.dll's signed copy after its first use."""
    nsi = (ROOT / "src-tauri" / "nsis" / "installer.nsi").read_text(encoding="utf-8")
    code = [line for line in nsi.splitlines() if not line.lstrip().startswith((";", "#"))]
    first_include = next(i for i, line in enumerate(code) if line.startswith("!include"))
    added = [i for i, line in enumerate(code) if "!addplugindir" in line]
    assert len(added) == 2 and max(added) < first_include
