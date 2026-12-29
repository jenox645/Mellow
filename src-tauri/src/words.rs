//! The shell's own words in the app's language: the tray, its notifications, the start page and the
//! native dialogs, which show with no page open. They are the page's dictionaries (gui/i18n/<id>.json;
//! build.rs puts the blocks used here into the program), read as gui/lib/i18n.js reads them: {name}
//! placeholders, plurals picked by `count`, English for whatever a language lacks.
//!
//! The language is config `ui_language` ("auto": the system's): from the config file at the start,
//! then from the backend's state, so a change in Config reaches the tray at once (main.rs apply_state).

use std::sync::{OnceLock, RwLock};

use serde_json::{Map, Value};

const DEFAULT_LANGUAGE: &str = "en";
static CURRENT: RwLock<Option<Words>> = RwLock::new(None);

fn dictionaries() -> &'static Map<String, Value> {
    static ALL: OnceLock<Map<String, Value>> = OnceLock::new();
    ALL.get_or_init(|| {
        serde_json::from_str(include_str!(concat!(env!("OUT_DIR"), "/words.json"))).expect("build.rs wrote a JSON object")
    })
}

/// One language's words.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Words(&'static str);

/// The words of the language in use.
pub fn current() -> Words {
    CURRENT.read().unwrap().unwrap_or(Words(DEFAULT_LANGUAGE))
}

/// Use config `ui_language`'s language from now on; whether that changed anything.
pub fn follow(setting: &str) -> bool {
    let new = Words::of(setting, &system_languages());
    CURRENT.write().unwrap().replace(new) != Some(new)
}

/// A text in the app's language.
pub fn t(key: &str, values: &[(&str, &str)]) -> String {
    current().t(key, values)
}

fn lookup<'a>(language: &str, key: &str) -> Option<&'a Value> {
    key.split('.').try_fold(dictionaries().get(language)?, |node, part| node.get(part))
}

/// The plural forms of the languages there are (Intl.PluralRules on the page): "one" or "other"
fn plural(language: &str, count: u64) -> &'static str {
    match language {
        "fr" if count < 2 => "one",
        _ if count == 1 => "one",
        _ => "other",
    }
}

fn fill(text: &str, values: &[(&str, &str)]) -> String {
    let mut out = String::new();
    let mut rest = text;
    // In one pass: a value that itself holds "{…}" (a title) is no placeholder
    while let Some(open) = rest.find('{') {
        out.push_str(&rest[..open]);
        let after = &rest[open + 1..];
        let value = after.find('}').and_then(|end| Some((end, values.iter().find(|(name, _)| *name == &after[..end])?.1)));
        match value {
            Some((end, value)) => {
                out.push_str(value);
                rest = &after[end + 1..];
            }
            None => {
                out.push('{');
                rest = after;
            }
        }
    }
    out + rest
}

impl Words {
    /// The language a setting means: one there is a dictionary for, else ("auto", unknown) the first
    /// of the system's languages with one ("fr_CA.UTF-8" → "fr"), else English.
    fn of(setting: &str, system: &[String]) -> Words {
        let known = |id: &str| dictionaries().get_key_value(id).map(|(id, _)| Words(id.as_str()));
        known(setting)
            .or_else(|| system.iter().find_map(|tag| known(&tag.split(['-', '_', '.', '@']).next()?.to_lowercase())))
            .unwrap_or(Words(DEFAULT_LANGUAGE))
    }

    /// The text of `key` ("shell.tray.show"), its plural form picked by the value named `count`.
    pub fn t(self, key: &str, values: &[(&str, &str)]) -> String {
        let count = values.iter().find(|(name, _)| *name == "count").and_then(|(_, n)| n.parse().ok()).unwrap_or(0);
        let text = |language: &str| match lookup(language, key)? {
            Value::String(text) => Some(text.as_str()),
            forms => forms.get(plural(language, count)).or(forms.get("other"))?.as_str(),
        };
        fill(text(self.0).or_else(|| text(DEFAULT_LANGUAGE)).unwrap_or(key), values)
    }

    /// A whole percentage: "42%", "42 %".
    pub fn percent(self, pct: f64) -> String {
        self.t("units.percent", &[("value", &format!("{pct:.0}"))])
    }

    /// The title and text of notification `id` (shell.notes.<id>), its values as the backend sends
    /// them (mellow/shell.py notify).
    pub fn note(self, id: &str, values: &Map<String, Value>) -> (String, String) {
        let mut texts: Vec<(&str, String)> = values
            .iter()
            .filter(|(_, value)| !value.is_null())
            .map(|(name, value)| (name.as_str(), value.as_str().map_or_else(|| value.to_string(), str::to_owned)))
            .collect();
        for (name, text) in &mut texts {
            if *name == "folder" && text.is_empty() {
                *text = self.t("shell.someFolder", &[]);
            }
        }
        if let Some(title) = values.get("error_title").and_then(Value::as_str) {
            texts.push(("why", self.explained(title, values.get("error_hint").and_then(Value::as_str).unwrap_or(""))));
        }
        let filled: Vec<(&str, &str)> = texts.iter().map(|(name, text)| (*name, text.as_str())).collect();
        (self.t(&format!("shell.notes.{id}.title"), &filled), self.t(&format!("shell.notes.{id}.body"), &filled))
    }

    /// An error as the backend explains it (mellow/errors.py, always in English), found by its title as
    /// the page finds it (gui/lib/server-text.js); one nobody translated stays as it came. Without a
    /// hint the title is a video's.
    fn explained(self, title: &str, hint: &str) -> String {
        let known = lookup(DEFAULT_LANGUAGE, "errors")
            .and_then(Value::as_object)
            .filter(|_| !hint.is_empty())
            .and_then(|errors| errors.iter().find(|(_, error)| error["title"] == title));
        let (title, hint) = match known {
            Some((code, _)) => (self.t(&format!("errors.{code}.title"), &[]), self.t(&format!("errors.{code}.hint"), &[])),
            None => (title.to_owned(), hint.to_owned()),
        };
        [title, hint].into_iter().filter(|part| !part.is_empty()).collect::<Vec<_>>().join(" — ")
    }
}

/// A text kept to be said later, or in two languages: the start page's error (its log line is in English).
#[derive(Debug, Clone, PartialEq)]
pub struct Text {
    key: &'static str,
    values: Vec<(&'static str, String)>,
}

impl Text {
    pub fn new(key: &'static str, values: &[(&'static str, &str)]) -> Text {
        Text { key, values: values.iter().map(|(name, value)| (*name, (*value).to_owned())).collect() }
    }

    /// A text that is the same in every language
    pub fn plain(text: &str) -> Text {
        Text::new("{text}", &[("text", text)])
    }

    fn within(&self, words: Words) -> String {
        words.t(self.key, &self.values.iter().map(|(name, value)| (*name, value.as_str())).collect::<Vec<_>>())
    }

    pub fn shown(&self) -> String {
        self.within(current())
    }

    pub fn logged(&self) -> String {
        self.within(Words(DEFAULT_LANGUAGE))
    }
}

/// The system's languages, best first: the ones the page's navigator.languages comes from.
#[cfg(target_os = "linux")]
fn system_languages() -> Vec<String> {
    gtk::glib::language_names().iter().map(|name| name.to_string()).collect()
}

#[cfg(windows)]
fn system_languages() -> Vec<String> {
    use windows_sys::Win32::Globalization::{GetUserPreferredUILanguages, MUI_LANGUAGE_NAME};
    let (mut count, mut length) = (0u32, 0u32);
    // The names one after the other ("fr-FR\0en-US\0\0"): asked for their length first
    unsafe {
        if GetUserPreferredUILanguages(MUI_LANGUAGE_NAME, &mut count, std::ptr::null_mut(), &mut length) == 0 {
            return Vec::new();
        }
        let mut names = vec![0u16; length as usize];
        if GetUserPreferredUILanguages(MUI_LANGUAGE_NAME, &mut count, names.as_mut_ptr(), &mut length) == 0 {
            return Vec::new();
        }
        String::from_utf16_lossy(&names).split('\0').filter(|name| !name.is_empty()).map(str::to_owned).collect()
    }
}

#[cfg(not(any(target_os = "linux", windows)))]
fn system_languages() -> Vec<String> {
    ["LC_ALL", "LC_MESSAGES", "LANG"].iter().filter_map(|name| std::env::var(name).ok()).filter(|l| !l.is_empty()).collect()
}

#[cfg(test)]
pub const EN: Words = Words("en");
#[cfg(test)]
pub const FR: Words = Words("fr");

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn note(words: Words, id: &str, values: Value) -> (String, String) {
        words.note(id, values.as_object().unwrap())
    }

    fn both(title: &str, body: &str) -> (String, String) {
        (title.into(), body.into())
    }

    #[test]
    fn the_language_a_setting_means() {
        let system = |tags: &[&str]| tags.iter().map(|t| t.to_string()).collect::<Vec<_>>();
        assert_eq!(Words::of("fr", &[]), FR);
        assert_eq!(Words::of("en", &system(&["fr-FR"])), EN);
        for french in ["fr", "fr-CA", "fr_FR.UTF-8", "FR"] {
            assert_eq!(Words::of("auto", &system(&["de_DE", french, "en"])), FR, "{french}");
        }
        assert_eq!(Words::of("auto", &system(&["de-DE", "C"])), EN);
        assert_eq!(Words::of("klingon", &[]), EN);
        assert_eq!(Words::of("", &system(&["fr-FR"])), FR);
    }

    #[test]
    fn plurals_placeholders_and_what_a_language_lacks() {
        let later = |words: Words, n: &str| words.t("shell.tip.later", &[("count", n), ("when", "02:00")]);
        assert_eq!(later(EN, "1"), "1 download at 02:00");
        assert_eq!(later(EN, "0"), "0 downloads, first at 02:00");
        assert_eq!(later(FR, "1"), "1 téléchargement à 02:00");
        assert_eq!(later(FR, "3"), "3 téléchargements, le premier à 02:00");
        assert_eq!(FR.t("no.such.key", &[]), "no.such.key");
        assert_eq!(fill("{a} {b} {c", &[("a", "{b}"), ("b", "2")]), "{b} 2 {c");
        assert_eq!((EN.percent(42.4), FR.percent(42.4)), ("42%".into(), "42\u{a0}%".into()));
    }

    #[test]
    fn notifications() {
        let found = json!({"count": 3, "folder": "Lo-fi"});
        assert_eq!(note(EN, "syncedAlone", found.clone()), both("3 new items in Lo-fi", "Synced in the background."));
        assert_eq!(note(FR, "syncedAlone", found), both("3 nouveautés dans Lo-fi", "Synchro faite en arrière-plan."));
        assert_eq!(note(EN, "synced", json!({"count": 1, "folder": ""})).0, "1 new item in a vault folder");
        assert_eq!(note(FR, "synced", json!({"count": 1, "folder": ""})).0, "1 nouveauté dans un dossier du Vault");
        assert_eq!(note(FR, "finished", json!({"count": 2})).1, "2 téléchargements enregistrés.");
    }

    #[test]
    fn a_failed_download_says_why_in_the_apps_language() {
        let error = &dictionaries()["en"]["errors"]["age_restricted"];
        let failed = json!({"error_title": error["title"], "error_hint": error["hint"]});
        let (title, body) = note(EN, "failed", failed.clone());
        assert_eq!(title, "Download failed");
        assert_eq!(body, format!("{} — {}", error["title"].as_str().unwrap(), error["hint"].as_str().unwrap()));
        assert!(note(FR, "failed", failed).1.starts_with("Vidéo avec limite d’âge — Il faut"));
        // One nobody translated, and one with no hint: its title is the video's, even when it reads like an error
        assert_eq!(note(FR, "failed", json!({"error_title": "Odd", "error_hint": "Why."})).1, "Odd — Why.");
        assert_eq!(note(FR, "failed", json!({"error_title": error["title"]})).1, error["title"].as_str().unwrap());
        assert_eq!(note(FR, "failed", json!({"error_title": ""})).1, "");
    }

    #[test]
    fn a_text_is_logged_in_english() {
        let text = Text::new("shell.backend.stopped", &[("log", "~/x.log")]);
        assert_eq!(text.logged(), "The MellowDLP backend stopped: see ~/x.log");
        assert_eq!(text.within(FR), "Le moteur de MellowDLP s’est arrêté : voir ~/x.log");
    }
}
