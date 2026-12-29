"""Windows code signing (docs/WINDOWS_SIGNING.md): sign our exes, check them, log in to Certum's cloud.

    python scripts/windows_signing.py login                 # release run: Certum's certificate becomes usable
    python scripts/windows_signing.py test-certificate      # pull request: a throwaway certificate instead
    python scripts/windows_signing.py sign <file>...        # what build_setup.py, Inno Setup and Tauri call
    python scripts/windows_signing.py check <file>...       # each file is signed, by our certificate, with a timestamp

The certificate is named by its SHA-1 thumbprint in MELLOW_SIGN_THUMBPRINT; without it nothing is
signed (build_setup.py builds as before). The key never leaves Certum: `login` starts their
SimplySign Desktop, which shows the cloud card to Windows as a smart card, and signtool asks it.

`login` reads CERTUM_USER (the SimplySign account's e-mail) and CERTUM_OTP_URI (the otpauth://
link its phone app was set up with) from the environment, never from the command line, and prints neither.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

THUMBPRINT_ENV = "MELLOW_SIGN_THUMBPRINT"
TIMESTAMP_URL = "http://time.certum.pl"        # so a signature stays valid once the certificate has expired
SIGN_TRIES = 4                                  # the timestamp server is on the network
SIGN_RETRY_SECS = 10

# SimplySign Desktop, one exact version: `/autologin <account> <code>` isn't in Certum's documentation, so
# another version may not take it. A new version = its URL and SHA-256 here, then a rehearsal run
SIMPLYSIGN_URL = ("https://www.files.certum.eu/software/SimplySignDesktop/Windows/9.4.7.95/"
                  "SimplySignDesktop-9.4.7.95-64-bit-en.msi")
SIMPLYSIGN_SHA256 = "d6a6c633514d72840bc50fc065dae0a43c1f9c5910677e5845ddc92c2038804b"
SIMPLYSIGN_EXE = r"Certum\SimplySign Desktop\SimplySignDesktop.exe"
LOGIN_TRIES = 3
LOGIN_WAIT_SECS = 60


def fail(message: str) -> None:
    raise SystemExit(f"windows_signing: {message}")


# ── The one-time code ─────────────────────────────────────────────────────────

def one_time_code(uri: str, now: float) -> tuple[str, float]:
    """(the code an authenticator app shows at `now`, the seconds it still lasts) for an
    otpauth://totp/… link (RFC 6238)."""
    parts = urlsplit(uri.strip())
    query = {k.lower(): v[0] for k, v in parse_qs(parts.query).items()}
    if parts.scheme != "otpauth" or parts.netloc.lower() != "totp" or not query.get("secret"):
        fail("CERTUM_OTP_URI isn't an otpauth://totp/… link with a secret")
    secret = re.sub(r"[\s-]", "", unquote(query["secret"])).upper().rstrip("=")
    digest = query.get("algorithm", "SHA1").lower().replace("-", "")
    if digest not in ("sha1", "sha256", "sha512"):
        fail("CERTUM_OTP_URI names an algorithm this script doesn't know")
    period, digits = int(query.get("period", 30)), int(query.get("digits", 6))
    try:
        key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    except ValueError:
        fail("CERTUM_OTP_URI's secret isn't base32")
    mac = hmac.new(key, int(now // period).to_bytes(8, "big"), digest).digest()
    at = mac[-1] & 0x0F
    number = int.from_bytes(mac[at:at + 4], "big") & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits), period - now % period


# ── signtool ──────────────────────────────────────────────────────────────────

def find_signtool() -> str:
    """The newest 64-bit signtool of the Windows SDK."""
    kits = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob("*/x64/signtool.exe"),
                   key=lambda p: [int(n) for n in re.findall(r"\d+", p.parent.parent.name)])
    if not found:
        fail(f"no signtool.exe under {kits}: install the Windows SDK's signing tools")
    return str(found[-1])


def thumbprint() -> str:
    value = re.sub(r"\s", "", os.environ.get(THUMBPRINT_ENV, "")).upper()
    if not re.fullmatch(r"[0-9A-F]{40}", value):
        fail(f"{THUMBPRINT_ENV} isn't a certificate's SHA-1 thumbprint (40 hex digits)")
    return value


def sign_command(signtool: str, thumb: str, files: list[str]) -> list[str]:
    return [signtool, "sign", "/sha1", thumb, "/fd", "sha256", "/tr", TIMESTAMP_URL, "/td", "sha256",
            "/d", "MellowDLP", "/du", "https://github.com/jenox645/Mellow", *files]


def sign(files: list[str]) -> None:
    missing = [f for f in files if not Path(f).is_file()]
    if missing or not files:
        fail(f"nothing to sign at {', '.join(missing) or '(no file given)'}")
    command = sign_command(find_signtool(), thumbprint(), files)
    for left in reversed(range(SIGN_TRIES)):
        if subprocess.run(command).returncode == 0:
            return
        if left:
            print(f"signtool failed: again in {SIGN_RETRY_SECS} s", flush=True)
            time.sleep(SIGN_RETRY_SECS)
    fail("signtool couldn't sign " + ", ".join(files))


# ── PowerShell ────────────────────────────────────────────────────────────────

def powershell(script: str, **env: str) -> str:
    """Run a script; values go in through the environment, never into its text."""
    # PowerShell 7 (the workflow's shell) leaves a PSModulePath whose modules Windows PowerShell can't load
    inherited = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                           "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'; "
                           "[Console]::OutputEncoding = [Text.Encoding]::UTF8; " + script],
                          env={**inherited, **env}, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        fail(f"PowerShell: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout.strip()


def problem(found: dict, thumb: str) -> str | None:
    """What is wrong with one file's signature, None when nothing is."""
    if found["status"] != "Valid":
        return f"its signature is {found['status']}"
    if (found["thumbprint"] or "").upper() != thumb:
        return f"signed by another certificate ({found['subject']})"
    if not found["timestamped"]:
        return "signed without a timestamp"
    return None


def check(files: list[str]) -> None:
    thumb, bad = thumbprint(), []
    if not files:
        fail("no file to check")
    for file in files:
        if not Path(file).is_file():
            bad.append(f"{file}: not there")
            continue
        found = json.loads(powershell(
            "$s = Get-AuthenticodeSignature -LiteralPath $env:MELLOW_FILE; @{status = [string]$s.Status; "
            "thumbprint = [string]$s.SignerCertificate.Thumbprint; subject = [string]$s.SignerCertificate.Subject; "
            "timestamped = [bool]$s.TimeStamperCertificate} | ConvertTo-Json -Compress", MELLOW_FILE=str(file)))
        wrong = problem(found, thumb)
        print(f"{file}: {wrong or 'signed by ' + found['subject']}", flush=True)
        if wrong:
            bad.append(f"{file}: {wrong}")
    if bad:
        fail("\n  ".join(["not signed as they should be:", *bad]))


# ── Which certificate ─────────────────────────────────────────────────────────

def use(thumb: str) -> None:
    """The following steps of the workflow sign with this certificate."""
    print(f"signing with certificate {thumb}", flush=True)
    if os.environ.get("GITHUB_ENV"):
        with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as env:
            env.write(f"{THUMBPRINT_ENV}={thumb}\n")


def test_certificate() -> None:
    """A certificate made here and trusted by this machine alone: a pull request goes through every
    signing step without Certum. Only on a throwaway CI machine: it adds a trusted root."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        fail("test-certificate changes what this computer trusts: only on a GitHub runner")
    use(powershell(
        "$c = New-SelfSignedCertificate -Type CodeSigningCert -Subject 'CN=MellowDLP test build' "
        "-CertStoreLocation Cert:\\CurrentUser\\My -NotAfter (Get-Date).AddDays(2); "
        "$f = Join-Path $env:RUNNER_TEMP 'mellow-test.cer'; Export-Certificate -Cert $c -FilePath $f | Out-Null; "
        "Import-Certificate -FilePath $f -CertStoreLocation Cert:\\LocalMachine\\Root | Out-Null; $c.Thumbprint"))


def card_certificates() -> list[dict]:
    """Certum's code signing certificates that Windows has a key for, the longest lasting first."""
    out = powershell(
        "$all = @(Get-ChildItem Cert:\\CurrentUser\\My -CodeSigningCert | Where-Object { $_.HasPrivateKey -and "
        "$_.Issuer -like '*Certum*' -and $_.NotAfter -gt (Get-Date) } | Sort-Object NotAfter -Descending | ForEach-Object { "
        "@{thumbprint = $_.Thumbprint; subject = $_.Subject; until = $_.NotAfter.ToString('yyyy-MM-dd')} }); "
        "ConvertTo-Json -Compress -InputObject $all")
    return json.loads(out or "[]")


def install_simplysign() -> Path:
    exe = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / SIMPLYSIGN_EXE
    if exe.is_file():
        return exe
    msi = Path(os.environ.get("RUNNER_TEMP") or os.environ.get("TEMP", ".")) / "simplysign.msi"
    for left in reversed(range(3)):
        try:
            with urllib.request.urlopen(SIMPLYSIGN_URL, timeout=60) as answer, open(msi, "wb") as out:
                while chunk := answer.read(1 << 20):
                    out.write(chunk)
            break
        except OSError as exc:
            if not left:
                fail(f"SimplySign Desktop couldn't be downloaded: {exc}")
            time.sleep(10)
    with open(msi, "rb") as f:
        got = hashlib.file_digest(f, "sha256").hexdigest()
    if got != SIMPLYSIGN_SHA256:
        fail(f"SimplySign Desktop isn't the file this script knows (SHA-256 {got}): not installed")
    done = subprocess.run(["msiexec", "/i", str(msi), "/qn", "/norestart"]).returncode
    if done not in (0, 3010) or not exe.is_file():       # 3010: installed, wants a restart
        fail(f"SimplySign Desktop didn't install (msiexec {done})")
    return exe


def login() -> None:
    user, uri = os.environ.get("CERTUM_USER", "").strip(), os.environ.get("CERTUM_OTP_URI", "").strip()
    if not user or not uri:
        fail("CERTUM_USER and CERTUM_OTP_URI aren't set (GitHub → Settings → Environments → windows-signing)")
    one_time_code(uri, 0)               # a link that can't work is said before a 280 MB download
    exe = install_simplysign()
    used = None
    for attempt in range(1, LOGIN_TRIES + 1):
        code, left = one_time_code(uri, time.time())
        while code == used or left < 10:        # Certum takes a code once; one about to end comes too late
            time.sleep(left + 1)
            code, left = one_time_code(uri, time.time())
        used = code
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::add-mask::{code}", flush=True)
        app = subprocess.Popen([str(exe), "/autologin", user, code])
        until = time.monotonic() + LOGIN_WAIT_SECS
        while time.monotonic() < until:
            found = card_certificates()
            if found:
                print(f"logged in; the certificate lasts until {found[0]['until']}")
                use(found[0]["thumbprint"])
                return
            time.sleep(3)
        print(f"login {attempt} of {LOGIN_TRIES}: no certificate after {LOGIN_WAIT_SECS} s", flush=True)
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(app.pid)], capture_output=True)
    fail("Certum's certificate didn't appear. Check the account, the otpauth link and that the certificate is "
         "activated; nothing was signed or published")


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):     # the publisher's name may have letters cp1252 lacks
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    command, files = (argv[0] if argv else ""), argv[1:]
    actions = {"login": login, "test-certificate": test_certificate}
    if command in actions and not files:
        actions[command]()
    elif command == "sign":
        sign(files)
    elif command == "check":
        check(files)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
