//! The app updating itself (tauri-plugin-updater). The backend decides when (its check is the
//! page's offer, mellow/app_update.py "tauri"); UPDATE reaches the shell as
//! {"type": "install_update"}. The shell reads the release's latest.json, downloads its bundle
//! (the Windows installer or the AppImage), checks the bundle's minisign signature against the
//! public key built in (tauri.conf.json plugins.updater), installs it and restarts.
//! Shell and backend are one bundle: they update together. Progress goes back to the backend
//! as {"cmd": "app_update", "stage", …}, which the page shows as it shows today's updater.

use std::sync::atomic::Ordering::SeqCst;

use serde_json::json;
use tauri::{AppHandle, Manager, Url};
use tauri_plugin_updater::UpdaterExt;

use crate::backend::Backend;
use crate::words::Text;
use crate::{notify, send, start_backend, Shell};

/// The test identity's identifier (tauri.test-identity.conf.json): the only build that takes
/// the test-only settings below
const TEST_IDENTIFIER: &str = "io.github.jenox645.mellowdlp.test";
/// Test only: a local release (scripts/update_e2e.py's feed, the backend's MELLOW_UPDATE_FEED):
/// the manifest is the latest.json next to it
const FEED_ENV: &str = "MELLOW_UPDATE_FEED";
/// Test only: the key that feed's bundles are signed with
const PUBKEY_ENV: &str = "MELLOW_UPDATE_PUBKEY";
/// Test only: download and verify, then stop (nothing installed)
const DRY_RUN_ENV: &str = "MELLOW_UPDATE_DRY_RUN";

/// The manifest of a test feed, for the test identity only (an installed app never takes one).
pub fn test_manifest(identifier: &str, feed: Option<&str>) -> Option<Url> {
    if identifier != TEST_IDENTIFIER {
        return None;
    }
    let (folder, _) = feed?.rsplit_once('/')?;
    Url::parse(&format!("{folder}/latest.json")).ok()
}

fn report(app: &AppHandle, stage: &str, extra: serde_json::Value) {
    let mut message = json!({ "stage": stage });
    if let (Some(m), Some(e)) = (message.as_object_mut(), extra.as_object()) {
        m.extend(e.clone());
    }
    send(app, "app_update", message);
}

/// Install the update the backend offered (`version`): on its own task; errors go to the page.
pub fn install(app: &AppHandle, version: String) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if let Err(e) = run(&app, &version).await {
            eprintln!("MellowDLP shell: update failed: {}", e.logged());
            let _ = marker(&app).map(std::fs::remove_file);
            app.state::<Shell>().quitting.store(false, SeqCst);
            if app.state::<Backend>().is_alive() {
                report(&app, "error", json!({ "message": e.shown() }));
            } else {
                // Windows: stopped for the installer, which then didn't start
                notify(&app, "notUpdated", json!({ "why": e.shown() }));
                if let Err(e) = start_backend(&app, false) {
                    crate::show_error(&app, e);
                }
            }
        }
    });
}

/// Left for the updated app, which is started with the arguments this one had (was_updated).
fn marker(app: &AppHandle) -> Option<std::path::PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join("updated"))
}

/// Whether this start is the one after an update (told once).
pub fn was_updated(app: &AppHandle) -> bool {
    marker(app).is_some_and(|file| std::fs::remove_file(file).is_ok())
}

/// Stop the backend before the files change (its queue is saved and offered again)
fn stop_backend(app: &AppHandle) {
    app.state::<Shell>().quitting.store(true, SeqCst);
    app.state::<Backend>().shut_down();
}

/// `key` with what the updater said
fn failed(key: &'static str, error: impl std::fmt::Display) -> Text {
    Text::new(key, &[("error", &error.to_string())])
}

async fn run(app: &AppHandle, offered: &str) -> Result<(), Text> {
    let test = app.config().identifier == TEST_IDENTIFIER;
    let mut builder = app.updater_builder();
    if let Some(manifest) = test_manifest(&app.config().identifier, std::env::var(FEED_ENV).ok().as_deref()) {
        builder = builder.endpoints(vec![manifest]).map_err(|e| failed("shell.update.unreadable", e))?;
        if let Ok(key) = std::env::var(PUBKEY_ENV) {
            builder = builder.pubkey(key);
        }
    }
    // Windows: the installer replaces the files once this process has exited
    let quit = app.clone();
    builder = builder.on_before_exit(move || stop_backend(&quit));
    let updater = builder.build().map_err(|e| failed("shell.update.unreadable", e))?;
    let update = updater
        .check()
        .await
        .map_err(|e| failed("shell.update.unreadable", e))?
        .ok_or_else(|| Text::new("shell.update.none", &[("version", &app.package_info().version.to_string())]))?;
    if update.version != offered {
        eprintln!("MellowDLP shell: offered {offered}, the manifest has {}", update.version);
    }
    let version = update.version.clone();
    let (mut got, mut shown) = (0u64, u64::MAX);
    let bytes = update
        .download(
            |chunk, total| {
                got += chunk as u64;
                let pct = total.filter(|t| *t > 0).map_or(0, |t| (got * 100 / t).min(100));
                if pct != shown {
                    shown = pct;
                    report(app, "downloading", json!({ "pct": pct, "version": version }));
                }
            },
            || {},
        )
        .await
        // The signature is checked here: a bundle the key didn't sign never installs
        .map_err(|e| failed("shell.update.unverified", e))?;
    if test && std::env::var_os(DRY_RUN_ENV).is_some() {
        eprintln!("MellowDLP shell: update {version} downloaded and verified ({} bytes), dry run", bytes.len());
        return Err(Text::plain(&format!("Dry run: {version} downloaded and its signature verified; nothing installed.")));
    }
    report(app, "installing", json!({ "version": version }));
    report(app, "restarting", json!({ "version": version }));
    if let Some(file) = marker(app) {
        let _ = file.parent().map(std::fs::create_dir_all);
        let _ = std::fs::write(file, &version);
    }
    // The AppImage first, then the backend: one that can't be replaced (a folder that isn't the
    // user's) left the page waiting for a restart, with no backend to say so
    update.install(bytes).map_err(|e| failed("shell.update.notInstalled", e))?;
    stop_backend(app);
    // Windows doesn't get here (the installer runs and this process exits); the AppImage
    // is replaced in place: start it again
    app.restart();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_test_identity_takes_a_test_feed() {
        let feed = Some("http://127.0.0.1:8765/release.json");
        assert_eq!(
            test_manifest(TEST_IDENTIFIER, feed).map(|u| u.to_string()).as_deref(),
            Some("http://127.0.0.1:8765/latest.json")
        );
        assert_eq!(test_manifest("io.github.jenox645.mellowdlp", feed), None);
        assert_eq!(test_manifest(TEST_IDENTIFIER, None), None);
    }
}
