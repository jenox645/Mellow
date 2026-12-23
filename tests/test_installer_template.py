"""src-tauri/nsis/installer.nsi: Tauri's own installer template with MellowDLP's two changes."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NSI = (ROOT / "src-tauri" / "nsis" / "installer.nsi").read_text(encoding="utf-8")
# Tauri's own file, by the @tauri-apps/cli version it comes with. A new CLI = its template's SHA-256 here
# (tauri-bundler's crate, src/bundle/windows/nsis/installer.nsi), once our two changes are redone on it
TAURI_TEMPLATES = {
    "2.13.1": "e313b8af98f5359f0008aeff78138e3b29e905537d79a30f4c709eaccecf4c10",
}
CODE = [line for line in NSI.splitlines() if not line.lstrip().startswith((";", "#"))]


def _without_our_changes(nsi: str) -> str:
    """Tauri's file again: our header, the dictionary and the install folder taken back out."""
    nsi = re.sub(r"\A(;[^\n]*\n)+", "", nsi)
    nsi = re.sub(r"  ; MellowDLP \(#207\):.*?SetCompressorDictSize 64\n  !endif\n", "", nsi, count=1, flags=re.S)
    return re.sub(r"      ; MellowDLP: under Programs(?:[^\n]*\n){2}( +StrCpy \$INSTDIR \"\$LOCALAPPDATA)\\Programs", r"\1",
                  nsi, count=1)


def test_the_template_is_tauris_for_the_version_we_build_with_plus_two_changes():
    """An older template misses that version's fixes, and may not know the values it is given. The content is
    compared, not only the version the header names."""
    cli = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["devDependencies"]["@tauri-apps/cli"]
    assert cli in TAURI_TEMPLATES, f"no template recorded for Tauri {cli}: src-tauri/nsis/installer.nsi is outdated"
    assert NSI.startswith(f"; Tauri {cli}'s NSIS template")
    assert hashlib.sha256(_without_our_changes(NSI).encode()).hexdigest() == TAURI_TEMPLATES[cli]


def test_an_install_never_lands_in_the_data_folder():
    assert any(line.strip() == r'StrCpy $INSTDIR "$LOCALAPPDATA\Programs\${PRODUCTNAME}"' for line in CODE)
    assert not any(re.search(r'\$INSTDIR "\$LOCALAPPDATA\\\$\{PRODUCTNAME\}"', line) for line in CODE)


def test_the_dictionary_is_64_mb():
    assert any(line.strip() == "SetCompressorDictSize 64" for line in CODE)


def test_plugin_folders_are_added_once_before_any_plugin_is_used():
    """makensis refuses a signed build that adds the folder of signed plugins again after a plugin's first use
    (in Tauri 2.12.6's template that was ${StrCase}, which calls System.dll). 2.13.1's still has the second
    line, but names a folder nothing defines any more: it adds nothing."""
    defined = {m[1] for line in CODE if (m := re.match(r"\s*!define (?:/\S+ )*(\w+)", line))}
    adding = [i for i, line in enumerate(CODE)
              if "!addplugindir" in line and set(re.findall(r"\$\{(\w+)\}", line)) <= defined]
    first_include = next(i for i, line in enumerate(CODE) if line.startswith("!include"))
    assert adding and max(adding) < first_include


def test_an_update_clears_the_old_libraries_but_only_once_the_app_is_closed():
    """Two yt_dlp-<version>.dist-info folders side by side: importlib.metadata reads the first by name."""
    nsis = json.loads((ROOT / "src-tauri" / "tauri.bundle.conf.json").read_text(encoding="utf-8"))["bundle"]["windows"]["nsis"]
    hooks = (ROOT / "src-tauri" / nsis["installerHooks"]).read_text(encoding="utf-8")
    macro = hooks.split("!macro NSIS_HOOK_PREINSTALL", 1)[1].split("!macroend", 1)[0]
    code = [line.strip() for line in macro.splitlines() if line.strip() and not line.strip().startswith(";")]
    assert code == [r'!insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"',
                    r'RMDir /r "$INSTDIR\backend\_internal"']
    install = NSI.split("Section Install", 1)[1]
    assert install.index("NSIS_HOOK_PREINSTALL") < install.index('File "${MAINBINARYSRCPATH}"')
    assert "../dist/MellowDLP-backend/" in (ROOT / "src-tauri" / "tauri.bundle.conf.json").read_text(encoding="utf-8")
