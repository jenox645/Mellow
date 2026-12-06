### Download

| File | For |
|---|---|
| [MellowDLP-{version}-windows-setup.exe](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-windows-setup.exe) | **Windows** installer (recommended) |
| [MellowDLP-{version}-windows-portable.exe](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-windows-portable.exe) | Windows, no install: one exe you keep anywhere |
| [MellowDLP-{version}-x86_64.AppImage](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-x86_64.AppImage) | **Linux**, any distro: `chmod +x` it and run it |
| [MellowDLP-{version}-linux-x86_64](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-linux-x86_64) | Linux, a plain binary |

#### The new desktop app (Tauri): try it

MellowDLP's own window, a tray icon, start with the system, a daily sync with the window closed, native dialogs. Install it by hand for now: copies of the app above don't move to it by themselves yet.

| File | For |
|---|---|
| [MellowDLP-{version}-windows-app-setup.exe](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-windows-app-setup.exe) | **Windows** (installs for you only, into `%LOCALAPPDATA%\Programs\MellowDLP`) |
| [MellowDLP-{version}-app-x86_64.AppImage](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-app-x86_64.AppImage) | **Linux**, any distro: `chmod +x` it and run it |
| [MellowDLP-{version}-linux-amd64.deb](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-linux-amd64.deb) | Debian, Ubuntu, Mint: `sudo apt install ./MellowDLP-{version}-linux-amd64.deb` |
| [MellowDLP-{version}-linux-x86_64.rpm](https://github.com/{repo}/releases/download/{tag}/MellowDLP-{version}-linux-x86_64.rpm) | Fedora: `sudo dnf install ./MellowDLP-{version}-linux-x86_64.rpm` |

Both apps keep their settings, history and downloads in the same place, so either one finds them. Run one at a time: a second one opens on the first.

**Already using MellowDLP?** No need to download: click UPDATE in its status bar.

Windows may say "Windows protected your PC": the exe isn't code-signed. Click **More info → Run anyway**. To check a file first, compare `certutil -hashfile <file> SHA256` (Linux: `sha256sum -c SHA256SUMS.txt --ignore-missing`) with `SHA256SUMS.txt`. To check it was built by this repository's release workflow, not uploaded by hand: `gh attestation verify <file> --repo {repo}` ([GitHub CLI](https://cli.github.com/)).

No ffmpeg yet? The app offers **GET FFMPEG** at its first start.
