"""Write the Tauri app's update manifest, latest.json (tauri-plugin-updater's static JSON).

    python scripts/updater_manifest.py <release folder> <version> <download URL prefix>

The release folder holds the bundles under their published names (constants.TAURI_ASSET_NAMES)
with each one's signature next to it (`<name>.sig`, made by `tauri build` with the updater's
private key). The manifest lists, per platform the app updates on (constants.TAURI_UPDATE_BUNDLES),
the bundle's URL (prefix + name) and its signature; its notes are the version's CHANGELOG.md
section. release.yml's publish job runs it and uploads latest.json and the .sig files with the
bundles; the installed app reads the latest release's copy. A bundle or signature missing is an
error: a release never goes out with an update some installs can't take.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mellow import changelog  # noqa: E402
from mellow.constants import TAURI_ASSET_NAMES, TAURI_UPDATE_BUNDLES, TAURI_UPDATE_MANIFEST  # noqa: E402


def manifest(folder: Path, version: str, prefix: str, notes: str | None = None) -> dict:
    platforms = {}
    for platform, bundle in TAURI_UPDATE_BUNDLES.items():
        name = TAURI_ASSET_NAMES[bundle].format(version=version)
        sig = folder / (name + ".sig")
        if not (folder / name).is_file():
            raise SystemExit(f"updater_manifest: {name} is missing from {folder}")
        if not sig.is_file():
            raise SystemExit(f"updater_manifest: {sig.name} is missing: was the build signed?")
        platforms[platform] = {"signature": sig.read_text(encoding="utf-8").strip(), "url": prefix + name}
    return {
        "version": version,
        "notes": changelog.section(version) if notes is None else notes,
        "pub_date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": platforms,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    folder, version, prefix = Path(argv[0]), argv[1], argv[2]
    data = manifest(folder, version, prefix)
    (folder / TAURI_UPDATE_MANIFEST).write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"{folder / TAURI_UPDATE_MANIFEST}: {version}, {', '.join(data['platforms'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
