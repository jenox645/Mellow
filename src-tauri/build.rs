use std::path::Path;

use serde_json::{Map, Value};

/// The blocks of the app's dictionaries (gui/i18n/<id>.json) the shell writes itself (src/words.rs)
const BLOCKS: &[&str] = &["shell", "errors", "units", "chrome"];

/// Every language's BLOCKS in one file, which src/words.rs carries: a new language is a new dictionary, as for the page.
fn gather_words() {
    let folder = Path::new("../gui/i18n");
    println!("cargo:rerun-if-changed={}", folder.display());
    let mut all = Map::new();
    for entry in std::fs::read_dir(folder).expect("gui/i18n is next to src-tauri") {
        let path = entry.expect("a file of gui/i18n").path();
        if path.extension().is_none_or(|ext| ext != "json") {
            continue;
        }
        println!("cargo:rerun-if-changed={}", path.display());
        let text = std::fs::read_to_string(&path).expect("a dictionary");
        let mut dictionary: Map<String, Value> = serde_json::from_str(&text).expect("a dictionary is a JSON object");
        dictionary.retain(|block, _| BLOCKS.contains(&block.as_str()));
        all.insert(path.file_stem().unwrap().to_string_lossy().into_owned(), Value::Object(dictionary));
    }
    let out = std::env::var_os("OUT_DIR").expect("cargo sets OUT_DIR");
    std::fs::write(Path::new(&out).join("words.json"), Value::Object(all).to_string()).expect("OUT_DIR is writable");
}

fn main() {
    gather_words();
    tauri_build::build()
}
