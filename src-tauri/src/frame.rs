//! Mellow's own title bar on Linux (#119): the page draws the band (gui/components/titlebar.jsx), as on
//! Windows, and the window has no header of the system's.
//!
//! GTK gets an empty title bar rather than no frame at all: it then still draws the window's shadow and
//! resizes from its edges, on GNOME, KDE and X11 alike. WebKitGTK doesn't know `app-region: drag`, so the
//! band's own work is done here, on the web view's mouse events, before the page sees them: drag to move,
//! double-click to maximise, right-click for the window menu. The three buttons are the page's.
//!
//! Its size and place are kept here too, not by the window-state plugin: tao counts the shadow in the
//! size it reports, so a window came back 52 px bigger, further up and left, at every start.
//!
//! `MELLOW_FRAME=system` keeps the system's title bar, for a desktop where this goes wrong.

/// The band's height, and the room its three buttons take at its right end, in CSS pixels
/// (`--titlebar-h` and `.titlebar-btn` in gui/index.html; a test compares them).
pub const BAND_HEIGHT: f64 = 32.0;
pub const BUTTONS_WIDTH: f64 = 3.0 * 46.0;

/// Whether the page draws the title bar: Windows and Linux; macOS isn't checked without its own.
pub fn custom() -> bool {
    cfg!(windows) || (cfg!(target_os = "linux") && !system_asked(std::env::var("MELLOW_FRAME").ok().as_deref()))
}

fn system_asked(frame: Option<&str>) -> bool {
    frame.is_some_and(|f| f.trim().eq_ignore_ascii_case("system"))
}

/// Whether a point of the page is on the part of the band that moves the window.
#[cfg_attr(not(target_os = "linux"), allow(dead_code))]
pub fn on_band(x: f64, y: f64, page_width: f64) -> bool {
    (0.0..BAND_HEIGHT).contains(&y) && x >= 0.0 && x < page_width - BUTTONS_WIDTH
}

/// Whether the window's size and place are kept here rather than by the window-state plugin.
pub fn keeps_place() -> bool {
    cfg!(target_os = "linux") && custom()
}

/// Set the new window up (before it is shown), as big as it was left or else `size`. Elsewhere
/// than on Linux the builder did it all.
pub fn set_up(window: &tauri::WebviewWindow, size: (f64, f64)) {
    #[cfg(target_os = "linux")]
    if custom() {
        linux::set_up(window, (size.0 as i32, size.1 as i32));
    }
    #[cfg(not(target_os = "linux"))]
    let _ = (window, size);
}

/// Remember where the window is (it closes, hides in the tray, or the app exits).
pub fn save_place(app: &tauri::AppHandle) {
    #[cfg(target_os = "linux")]
    linux::save_place(app);
    #[cfg(not(target_os = "linux"))]
    let _ = app;
}

/// The system's own title bar back, or not: another MellowDLP's page draws none.
pub fn system(window: &tauri::WebviewWindow, wanted: bool) {
    #[cfg(target_os = "linux")]
    if custom() && wanted {
        linux::system(window);
    }
    #[cfg(not(target_os = "linux"))]
    let _ = window.set_decorations(wanted || !custom());
}

#[cfg(target_os = "linux")]
mod linux {
    use gtk::gdk::{EventMask, EventType, ModifierType, WindowState};
    use gtk::glib::Propagation::{Proceed, Stop};
    use gtk::prelude::*;
    use serde::{Deserialize, Serialize};
    use std::cell::Cell;
    use std::path::PathBuf;
    use std::rc::Rc;
    use std::sync::Mutex;
    use tauri::{AppHandle, Manager, WebviewWindow};

    const LEFT: u32 = 1;
    const RIGHT: u32 = 3;

    /// The window without its shadow, as it is when it's neither maximised, tiled nor full screen
    #[derive(Debug, Clone, Copy, PartialEq, Serialize, Deserialize)]
    pub struct Place {
        width: i32,
        height: i32,
        x: i32,
        y: i32,
    }

    static PLACE: Mutex<Option<Place>> = Mutex::new(None);

    fn place_file(app: &AppHandle) -> Option<PathBuf> {
        Some(app.path().app_config_dir().ok()?.join("window-place.json"))
    }

    pub fn save_place(app: &AppHandle) {
        let (Some(place), Some(file)) = (*PLACE.lock().unwrap(), place_file(app)) else { return };
        let saved = file.parent().map_or(Ok(()), std::fs::create_dir_all)
            .and_then(|()| std::fs::write(&file, serde_json::to_vec(&place).unwrap_or_default()));
        if let Err(e) = saved {
            eprintln!("MellowDLP shell: couldn't save the window's place: {e}");
        }
    }

    fn saved_place(app: &AppHandle) -> Option<Place> {
        let place: Place = serde_json::from_slice(&std::fs::read(place_file(app)?).ok()?).ok()?;
        (place.width > 0 && place.height > 0).then_some(place)
    }

    /// The band has to be in reach: a screen that is gone would leave the window where nobody sees it
    fn on_a_screen(place: &Place) -> bool {
        let Some(display) = gtk::gdk::Display::default() else { return false };
        let (x, y) = (place.x + place.width / 2, place.y + super::BAND_HEIGHT as i32 / 2);
        (0..display.n_monitors()).filter_map(|n| display.monitor(n)).any(|monitor| {
            let area = monitor.workarea();
            (area.x()..area.x() + area.width()).contains(&x) && (area.y()..area.y() + area.height()).contains(&y)
        })
    }

    /// The window comes back where it was left, on a new start or from the tray (window managers put a
    /// window that was hidden in the middle again). Once it's on screen: a place given before that is
    /// the shadow's corner, not the window's. Wayland places windows itself.
    fn keep_in_place(frame: &gtk::ApplicationWindow, saved: Option<Place>) {
        let to = Rc::new(Cell::new(saved));
        let left = to.clone();
        frame.connect_hide(move |_| left.set(*PLACE.lock().unwrap()));
        frame.connect_map_event(move |frame, _| {
            if let Some(place) = to.take().filter(on_a_screen) {
                frame.move_(place.x, place.y);
            }
            Proceed
        });
    }

    fn follow_place(frame: &gtk::ApplicationWindow) {
        frame.connect_configure_event(|frame, _| {
            let moved = WindowState::MAXIMIZED | WindowState::FULLSCREEN | WindowState::TILED | WindowState::ICONIFIED;
            if frame.window().is_some_and(|w| !w.state().intersects(moved)) {
                let ((width, height), (x, y)) = (frame.size(), frame.position());
                *PLACE.lock().unwrap() = Some(Place { width, height, x, y });
            }
            false
        });
    }

    pub fn set_up(window: &WebviewWindow, size: (i32, i32)) {
        on_main(window, move |window| {
            let Ok(frame) = window.gtk_window() else { return };
            let saved = saved_place(window.app_handle());
            let (width, height) = saved.map_or(size, |place| (place.width, place.height));
            frame.resize(width, height);
            keep_in_place(&frame, saved);
            let header = gtk::EventBox::new();
            style(&header, "* { background: none; border: none; box-shadow: none; }");
            frame.set_titlebar(Some(&header));
            frame.set_decorated(true); // the shadow and the edges; the header is the empty box
            colour_edge(&frame);
            follow_place(&frame);
            let _ = window.with_webview(|view| {
                let view: gtk::Widget = view.inner().upcast();
                if let Some(Ok(frame)) = view.toplevel().map(|top| top.downcast::<gtk::Window>()) {
                    band(&frame, view);
                }
            });
        });
    }

    /// X11 with no compositor has no shadow: GTK draws a solid edge to resize from instead, white in a
    /// light GTK theme. It takes the colour of the page.
    fn colour_edge(frame: &gtk::ApplicationWindow) {
        let (r, g, b) = crate::theme::saved().rgb;
        style(frame, &format!(
            "window.solid-csd decoration {{ background: rgb({r},{g},{b}); border-color: rgb({r},{g},{b}); box-shadow: none; }}"
        ));
    }

    fn style(widget: &impl IsA<gtk::Widget>, css: &str) {
        let provider = gtk::CssProvider::new();
        if provider.load_from_data(css.as_bytes()).is_ok() {
            widget.style_context().add_provider(&provider, gtk::STYLE_PROVIDER_PRIORITY_APPLICATION);
        }
    }

    pub fn system(window: &WebviewWindow) {
        on_main(window, |window| {
            if let Ok(frame) = window.gtk_window() {
                // GTK's own header, which looks like the system's. With none at all the system draws one,
                // but the room the shadow took stays around the page
                let header = gtk::HeaderBar::new();
                header.set_title(Some(crate::WINDOW_TITLE));
                header.set_show_close_button(true);
                header.show_all();
                frame.set_titlebar(Some(&header));
            }
        });
    }

    /// GTK belongs to the main thread, and a window reopened from the tray is built on another.
    fn on_main(window: &WebviewWindow, work: impl FnOnce(&WebviewWindow) + Send + 'static) {
        let (done, wait) = std::sync::mpsc::channel();
        let ours = window.clone();
        let queued = window.app_handle().run_on_main_thread(move || {
            work(&ours);
            let _ = done.send(());
        });
        if queued.is_ok() {
            let _ = wait.recv();
        }
    }

    fn band(frame: &gtk::Window, view: gtk::Widget) {
        view.add_events(EventMask::BUTTON_PRESS_MASK | EventMask::BUTTON_RELEASE_MASK | EventMask::BUTTON1_MOTION_MASK);
        // Where the button went down on the band, until it moves the window or comes up
        let pressed = Rc::new(Cell::new(None::<(f64, f64)>));
        let (window, start) = (frame.clone(), pressed.clone());
        view.connect_button_press_event(move |view, event| {
            let (x, y) = event.position();
            // No band over a video in full screen, nor under the system's title bar
            let full = window.window().is_some_and(|w| w.state().contains(WindowState::FULLSCREEN));
            let ours = window.titlebar().is_some_and(|bar| bar.is::<gtk::EventBox>());
            if full || !ours || !super::on_band(x, y, view.allocated_width().into()) {
                return Proceed;
            }
            match (event.event_type(), event.button()) {
                (EventType::ButtonPress, LEFT) => start.set(Some(event.root())),
                (EventType::DoubleButtonPress, LEFT) => {
                    start.set(None);
                    if window.is_maximized() { window.unmaximize() } else { window.maximize() }
                }
                (EventType::ButtonPress, RIGHT) => {
                    if let Some(w) = window.window() {
                        w.show_window_menu(&mut event.clone());
                    }
                }
                _ => {}
            }
            // The page never hears of it: the window manager takes the mouse for a move, and
            // a page that saw the button go down would wait for it to come up
            Stop
        });
        let (window, start) = (frame.clone(), pressed.clone());
        view.connect_motion_notify_event(move |view, event| {
            let Some((from_x, from_y)) = start.get() else { return Proceed };
            if !event.state().contains(ModifierType::BUTTON1_MASK) {
                start.set(None);
                return Proceed;
            }
            // Only once it moves: a move begun on the press would swallow a double-click
            let (x, y) = event.root();
            if view.drag_check_threshold(from_x as i32, from_y as i32, x as i32, y as i32) {
                start.set(None);
                window.begin_move_drag(LEFT as i32, x as i32, y as i32, event.time());
            }
            Stop
        });
        view.connect_button_release_event(move |_, event| {
            if event.button() == LEFT && pressed.take().is_some() { Stop } else { Proceed }
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_band_moves_the_window_and_its_buttons_do_not() {
        assert!(on_band(0.0, 0.0, 1280.0) && on_band(1141.0, 31.0, 1280.0));
        assert!(!on_band(1142.0, 10.0, 1280.0), "minimise is the page's");
        assert!(!on_band(600.0, 32.0, 1280.0), "the page starts under the band");
        assert!(!on_band(-1.0, 5.0, 1280.0));
    }

    /// The same sizes as the page's
    #[test]
    fn the_band_is_the_one_the_page_draws() {
        let css = include_str!("../../gui/index.html");
        assert!(css.contains(&format!("html.has-titlebar{{--titlebar-h:{BAND_HEIGHT}px}}")));
        assert!(css.contains(&format!("position:relative;width:{}px;border:0", BUTTONS_WIDTH / 3.0)));
        let bar = include_str!("../../gui/components/titlebar.jsx");
        assert_eq!(bar.matches("<button className=\"titlebar-btn").count(), 3);
    }

    #[test]
    fn the_system_frame_can_be_asked_for() {
        assert!(system_asked(Some("system")) && system_asked(Some(" System ")));
        assert!(!system_asked(None) && !system_asked(Some("")) && !system_asked(Some("mellow")));
    }
}
