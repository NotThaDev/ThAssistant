//! Tha for the computer: the menu, the pairing window, and the two commands of tha_computer.py that do the work.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod program;
mod status;

use std::fs::{self, File};
use std::io::Write;
use std::path::PathBuf;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use serde::Serialize;
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Emitter, Manager, RunEvent, State, WebviewUrl, WebviewWindowBuilder, WindowEvent, Wry};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};

use program::Program;
use status::{CODE_PROMPT, Status};

const PRIVACY_SETTINGS: &str = "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation";

#[derive(Clone, Copy, Default, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
enum Step {
    Move, // outside Applications
    #[default]
    Address,
    Connecting,
    Code,
    Checking,
    Done,
}

/// What the window shows. ui/app.js only draws it.
#[derive(Clone, Default, Serialize)]
struct View {
    step: Step,
    message: String, // an error, or the last words of the program when the step is Done
    server: String,
}

#[derive(Default)]
struct Data {
    status: Status,
    paired: Option<String>, // the server
    view: View,
    runner: Option<Program>,
    pairing: Option<Program>,
    attempt: u64, // the output of an older pairing is ignored
    log: Option<File>,
}

/// Never held while the menu changes: that waits for the main thread, which can be waiting for this.
struct Tha(Mutex<Data>);

struct Items {
    state: MenuItem<Wry>,
    permission: MenuItem<Wry>,
    login: CheckMenuItem<Wry>,
}

fn home(app: &AppHandle) -> PathBuf {
    app.path().home_dir().expect("no home folder")
}

fn log_path(app: &AppHandle) -> PathBuf {
    home(app).join("Library/Logs/tha-computer.log")
}

/// Shows the current state in the menu, the icon and the window.
fn refresh(app: &AppHandle) {
    let tha = app.state::<Tha>();
    let (status, paired, view) = {
        let data = tha.0.lock().unwrap();
        (data.status.clone(), data.paired.clone(), data.view.clone())
    };
    let text = match paired {
        None => "Not paired".to_string(),
        Some(_) if status.refused => "Pair again: the server changed or removed this computer".to_string(),
        Some(server) if status.connected => format!("Connected to {server}"),
        Some(server) => format!("Connecting to {server}…"),
    };
    let items = app.state::<Items>();
    let _ = items.state.set_text(&text);
    let _ = items.permission.set_enabled(status.permission_missing);
    let _ = items.permission.set_text(if status.permission_missing {
        "Permission missing: open System Settings"
    } else {
        "Permissions: ok"
    });
    let _ = items.login.set_checked(app.autolaunch().is_enabled().unwrap_or(false));
    if let Some(tray) = app.tray_by_id("tha") {
        let icon = if status.connected {
            tauri::include_image!("icons/tray.png")
        } else {
            tauri::include_image!("icons/tray-off.png")
        };
        let _ = tray.set_icon_templated(Some(icon));
        let _ = tray.set_tooltip(Some(format!("Tha: {text}")));
    }
    let _ = app.emit("view", view);
}

// --- the connection ---

fn read_config(app: &AppHandle) -> Option<String> {
    let text = fs::read(home(app).join("Library/Application Support/Tha/computer.json")).ok()?;
    let config: serde_json::Value = serde_json::from_slice(&text).ok()?;
    config["token"].as_str()?;
    Some(config["server"].as_str()?.to_string())
}

/// Starts `run`, if this computer is paired, no pairing is going on and it is not running yet.
fn run(app: &AppHandle) {
    let tha = app.state::<Tha>();
    let mut data = tha.0.lock().unwrap();
    if data.runner.is_some() || data.pairing.is_some() || data.paired.is_none() {
        return;
    }
    data.status = Status::default();
    let (lines, exit) = (app.clone(), app.clone());
    let started = Program::start(
        app,
        &["run", "--with-parent"],
        move |line| {
            {
                let tha = lines.state::<Tha>();
                let mut data = tha.0.lock().unwrap();
                if let Some(log) = &mut data.log {
                    let _ = writeln!(log, "{line}");
                }
                data.status.read(&line);
            }
            refresh(&lines);
        },
        move |_| {
            {
                let tha = exit.state::<Tha>();
                let mut data = tha.0.lock().unwrap();
                data.runner = None;
                data.status.connected = false;
            }
            refresh(&exit);
            run_later(&exit);
        },
    );
    match started {
        Ok(program) => data.runner = Some(program),
        Err(_) => run_later(app),
    }
}

fn run_later(app: &AppHandle) {
    let app = app.clone();
    thread::spawn(move || {
        thread::sleep(Duration::from_secs(10));
        run(&app);
    });
}

// --- the pairing ---

#[tauri::command]
fn view(tha: State<Tha>) -> View {
    tha.0.lock().unwrap().view.clone()
}

#[tauri::command]
fn connect(app: AppHandle, server: String) {
    {
        let tha = app.state::<Tha>();
        let mut data = tha.0.lock().unwrap();
        if data.view.step != Step::Address {
            return;
        }
        data.attempt += 1;
        let (mine, first_time) = (data.attempt, data.paired.is_none());
        data.view = View {
            step: Step::Connecting,
            message: String::new(),
            server: server.clone(),
        };
        let (lines, exit) = (app.clone(), app.clone());
        let last = std::sync::Arc::new(Mutex::new(String::new()));
        let final_words = last.clone();
        let started = Program::start(
            &app,
            &["pair", &server],
            move |line| {
                let mut last = last.lock().unwrap();
                if line != CODE_PROMPT {
                    *last = line;
                    return;
                }
                {
                    let tha = lines.state::<Tha>();
                    let mut data = tha.0.lock().unwrap();
                    if data.attempt != mine {
                        return;
                    }
                    data.view.step = Step::Code;
                    data.view.message = std::mem::take(&mut last);
                }
                refresh(&lines);
            },
            move |ok| {
                let message = final_words.lock().unwrap().clone();
                pairing_ended(&exit, mine, ok, message, first_time);
            },
        );
        match started {
            Ok(program) => {
                data.pairing = Some(program);
                if let Some(runner) = &data.runner {
                    runner.stop(); // it starts again with the new pairing
                }
            }
            Err(_) => {
                data.view.step = Step::Address;
                data.view.message = "The program inside the app does not start. Download Tha again.".to_string();
            }
        }
    }
    refresh(&app);
}

fn pairing_ended(app: &AppHandle, attempt: u64, ok: bool, mut message: String, first_time: bool) {
    {
        let tha = app.state::<Tha>();
        let mut data = tha.0.lock().unwrap();
        if data.attempt != attempt {
            return; // the window was closed
        }
        if message.starts_with("Could not reach the server") && cfg!(target_os = "macos") {
            message += " If macOS asked about the local network, allow it and try again.";
        }
        data.pairing = None;
        data.view.step = if ok { Step::Done } else { Step::Address };
        data.view.message = message;
        data.paired = read_config(app);
    }
    if ok && first_time {
        let _ = app.autolaunch().enable();
    }
    refresh(app);
    run(app);
}

#[tauri::command]
fn send_code(app: AppHandle, code: String) {
    {
        let tha = app.state::<Tha>();
        let mut data = tha.0.lock().unwrap();
        if data.view.step != Step::Code || code.len() != 8 || !code.bytes().all(|b| b.is_ascii_digit()) {
            return;
        }
        data.view.step = Step::Checking;
        if let Some(pairing) = &mut data.pairing {
            pairing.send(&code);
        }
    }
    refresh(&app);
}

#[tauri::command]
fn done(window: tauri::WebviewWindow) {
    let _ = window.close();
}

fn show_window(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.set_focus();
        return;
    }
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::default())
        .title("Tha")
        .inner_size(400.0, 470.0)
        .resizable(false)
        .center()
        .focused(true)
        .build();
    let Ok(window) = window else { return };
    let _ = window.set_focus();
    let app = app.clone();
    window.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            window_closed(&app);
        }
    });
}

fn window_closed(app: &AppHandle) {
    {
        let tha = app.state::<Tha>();
        let mut data = tha.0.lock().unwrap();
        if data.view.step == Step::Move {
            app.exit(0);
            return;
        }
        data.attempt += 1;
        if let Some(pairing) = data.pairing.take() {
            pairing.stop();
            data.paired = read_config(app); // it may have ended just now
        }
        data.view = View {
            server: data.view.server.clone(),
            ..Default::default()
        };
    }
    run(app);
}

// --- the start ---

/// Elsewhere macOS can run a temporary copy, and the start at login would break.
#[cfg(target_os = "macos")]
fn installed(app: &AppHandle) -> bool {
    std::env::current_exe()
        .is_ok_and(|exe| exe.starts_with("/Applications") || exe.starts_with(home(app).join("Applications")))
}

/// The LaunchAgent of install.sh: two programs with the same pairing would disconnect each other.
#[cfg(target_os = "macos")]
fn remove_developer_install(app: &AppHandle) {
    let agent = home(app).join("Library/LaunchAgents/com.thassistant.computer.plist");
    if agent.exists() {
        let _ = std::process::Command::new("/bin/launchctl")
            .arg("unload")
            .arg(&agent)
            .status();
        let _ = fs::remove_file(agent);
    }
}

fn setup(app: &mut tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    #[cfg(target_os = "macos")]
    app.set_activation_policy(tauri::ActivationPolicy::Accessory);

    #[cfg(target_os = "macos")]
    let installed = installed(app.handle());
    #[cfg(not(target_os = "macos"))]
    let installed = true;
    if installed {
        // Not for a copy outside Applications: it would keep the good one from starting.
        app.handle().plugin(tauri_plugin_single_instance::init(|app, _, _| show_window(app)))?;
    }

    let state = MenuItem::with_id(app, "state", "Not paired", false, None::<&str>)?;
    let permission = MenuItem::with_id(app, "permission", "Permissions: ok", false, None::<&str>)?;
    let login = CheckMenuItem::with_id(app, "login", "Start at login", installed, false, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &state,
            &permission,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "pair", "Pair with a server…", installed, None::<&str>)?,
            &login,
            &MenuItem::with_id(app, "log", "Open the log", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "quit", "Quit Tha", true, None::<&str>)?,
        ],
    )?;
    TrayIconBuilder::with_id("tha")
        .menu(&menu)
        .on_menu_event(|app, event| menu_event(app, event.id.as_ref()))
        .build(app)?;
    app.manage(Items {
        state,
        permission,
        login,
    });

    let app = app.handle();
    if !installed {
        app.state::<Tha>().0.lock().unwrap().view.step = Step::Move;
        refresh(app);
        show_window(app);
        return Ok(());
    }
    #[cfg(target_os = "macos")]
    remove_developer_install(app);
    let paired = read_config(app);
    let first_time = paired.is_none();
    {
        let tha = app.state::<Tha>();
        let mut data = tha.0.lock().unwrap();
        data.log = File::create(log_path(app)).ok(); // it starts again with the app
        data.view.server = paired.clone().unwrap_or("localhost".to_string());
        data.paired = paired;
    }
    refresh(app);
    run(app);
    if first_time {
        show_window(app);
    }
    Ok(())
}

fn menu_event(app: &AppHandle, id: &str) {
    match id {
        "pair" => show_window(app),
        "permission" => _ = tauri_plugin_opener::open_url(PRIVACY_SETTINGS, None::<&str>),
        "log" => _ = tauri_plugin_opener::open_path(log_path(app), None::<&str>),
        "login" => {
            let login = app.autolaunch();
            let _ = if login.is_enabled().unwrap_or(false) {
                login.disable()
            } else {
                login.enable()
            };
            refresh(app);
        }
        "quit" => app.exit(0),
        _ => {}
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, None))
        .manage(Tha(Mutex::default()))
        .invoke_handler(tauri::generate_handler![view, connect, send_code, done])
        .setup(setup)
        .build(tauri::generate_context!())
        .expect("Tha cannot start")
        .run(|app, event| match event {
            RunEvent::ExitRequested { api, code: None, .. } => api.prevent_exit(), // the last window was closed
            #[cfg(target_os = "macos")]
            RunEvent::Reopen { .. } => show_window(app),
            RunEvent::Exit => {
                let tha = app.state::<Tha>();
                let data = tha.0.lock().unwrap();
                data.pairing.iter().chain(&data.runner).for_each(Program::stop);
            }
            _ => {}
        });
}
