//! The window's colour while the backend starts: the saved theme's background (its `--bg`),
//! so the window opens in the colour the page's own loading screen then draws on. The shell
//! draws nothing else: the theme's LoadingScreen is the one start screen.

use std::path::{Path, PathBuf};

use serde_json::Value;

/// Each theme's `--bg` (gui/index.html for Classic, gui/themes/<id>.css for the others;
/// tests/test_shell_channel.py checks they agree) and whether it is a light theme.
const BACKGROUNDS: &[(&str, (u8, u8, u8), bool)] = &[
    ("classic", (0x07, 0x09, 0x0F), false),
    ("classic-light", (0xEC, 0xEE, 0xF1), true),
    ("tactical", (0x0D, 0x0E, 0x10), false),
    ("archive", (0xF6, 0xF8, 0xFB), true),
    ("studio", (0xF4, 0xF4, 0xF1), true),
];

/// constants.UI_THEME_RENAMED: an id a newer version renamed
const RENAMED: &[(&str, &str)] = &[("whitetech", "classic-light")];

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Background {
    pub rgb: (u8, u8, u8),
    pub light: bool,
}

impl Background {
    pub fn color(self) -> tauri::window::Color {
        let (r, g, b) = self.rgb;
        tauri::window::Color(r, g, b, 255)
    }
}

/// The background of theme `id` (a renamed id's new one); Classic's for anything unknown.
pub fn background_of(id: Option<&str>) -> Background {
    let id = id.map(|id| RENAMED.iter().find(|(old, _)| *old == id).map_or(id, |(_, new)| new));
    let found = id.and_then(|id| BACKGROUNDS.iter().find(|(name, _, _)| *name == id));
    let (_, rgb, light) = *found.unwrap_or(&BACKGROUNDS[0]);
    Background { rgb, light }
}

/// A text setting (`ui_theme`, `ui_language`) from the config file's text (config.load_config's file), if it has one.
pub fn setting_in(config: &str, key: &str) -> Option<String> {
    let saved: Value = serde_json::from_str(config).ok()?;
    saved.get(key)?.as_str().map(str::to_owned)
}

/// The config file the backend reads: `~/.mellow_dlp.json` (Python's `Path.home()`).
fn config_path() -> Option<PathBuf> {
    let home = if cfg!(windows) { std::env::var_os("USERPROFILE") } else { std::env::var_os("HOME") };
    home.filter(|h| !h.is_empty()).map(|h| Path::new(&h).join(".mellow_dlp.json"))
}

/// A text setting as the config file has it now.
pub fn saved_setting(key: &str) -> Option<String> {
    let text = config_path().and_then(|path| std::fs::read_to_string(path).ok())?;
    setting_in(&text, key)
}

/// The saved theme's background (Classic's without a config file or a theme in it).
pub fn saved() -> Background {
    background_of(saved_setting("ui_theme").as_deref())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn each_theme_has_its_background() {
        assert_eq!(background_of(Some("classic")).rgb, (0x07, 0x09, 0x0F));
        assert_eq!(background_of(Some("classic-light")), Background { rgb: (0xEC, 0xEE, 0xF1), light: true });
        assert_eq!(background_of(Some("tactical")), Background { rgb: (0x0D, 0x0E, 0x10), light: false });
        assert!(background_of(Some("archive")).light && background_of(Some("studio")).light);
    }

    #[test]
    fn a_renamed_or_unknown_theme() {
        assert_eq!(background_of(Some("whitetech")), background_of(Some("classic-light")));
        assert_eq!(background_of(Some("no-such-theme")), background_of(Some("classic")));
        assert_eq!(background_of(None), background_of(Some("classic")));
    }

    #[test]
    fn the_theme_from_the_config_file() {
        assert_eq!(setting_in(r#"{"ui_theme": "tactical", "download_workers": 2}"#, "ui_theme").as_deref(), Some("tactical"));
        assert_eq!(setting_in(r#"{"download_workers": 2}"#, "ui_theme"), None);
        assert_eq!(setting_in(r#"{"ui_theme": 3}"#, "ui_theme"), None);
        assert_eq!(setting_in("not json", "ui_theme"), None);
    }
}
