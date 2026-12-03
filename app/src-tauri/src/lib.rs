mod demo;
mod engine;
mod flow;
mod model;
mod packet;
mod pcap;

use engine::{Engine, Source};
use pcap::{Interface, Pcap};
use serde::Serialize;
use std::net::UdpSocket;
use tauri::{AppHandle, Manager, RunEvent, State};

/// Помилка, яку інтерфейс пояснює користувачу: code – вид проблеми, detail – технічний текст.
#[derive(Serialize)]
struct UiError {
    code: &'static str,
    detail: String,
}

impl From<pcap::Error> for UiError {
    fn from(e: pcap::Error) -> Self {
        match e {
            pcap::Error::Missing => UiError { code: "no_driver", detail: String::new() },
            pcap::Error::Open(detail) => {
                let low = detail.to_lowercase();
                let denied = low.contains("permission") || low.contains("denied") || low.contains("permitted");
                UiError { code: if denied { "no_permission" } else { "open_failed" }, detail }
            }
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Network {
    interfaces: Vec<Interface>,
    /// Інтерфейс, через який комп'ютер виходить в інтернет.
    default_name: Option<String>,
}

/// Локальна адреса маршруту за замовчуванням. connect() для UDP нічого не надсилає в мережу.
fn local_address() -> Option<String> {
    let socket = UdpSocket::bind("0.0.0.0:0").ok()?;
    socket.connect("192.0.2.1:9").ok()?;
    Some(socket.local_addr().ok()?.ip().to_string())
}

#[tauri::command]
fn network() -> Result<Network, UiError> {
    let interfaces = Pcap::load()?.interfaces()?;
    let local = local_address();
    let default = interfaces.iter().find(|i| i.addresses.iter().any(|a| Some(a) == local.as_ref())).or(interfaces.first());
    let default_name = default.map(|i| i.name.clone());
    Ok(Network { interfaces, default_name })
}

#[tauri::command(async)]
fn start_live(app: AppHandle, engine: State<Engine>, device: String) -> Result<u64, UiError> {
    let capture = Pcap::load()?.open(&device)?;
    Ok(engine.start(app, Source::Live(capture)))
}

#[tauri::command(async)]
fn start_demo(app: AppHandle, engine: State<Engine>, scenario: String) -> Result<u64, UiError> {
    let index = demo::scenario_index(&scenario).ok_or(UiError { code: "bad_scenario", detail: scenario })?;
    Ok(engine.start(app, Source::Demo(index)))
}

#[tauri::command(async)]
fn stop(engine: State<Engine>) {
    engine.stop();
}

#[tauri::command]
fn flow_features(engine: State<Engine>, id: u64) -> Option<Vec<f64>> {
    engine.features(id)
}

#[tauri::command]
fn model_info() -> serde_json::Value {
    serde_json::from_str(include_str!("../assets/model_info.json")).expect("пошкоджений model_info.json")
}

/// Записує текст у «Завантаження» і повертає шлях. Ім'я формує застосунок; розділювачі шляху заборонено.
#[tauri::command(async)]
fn save_report(app: AppHandle, name: String, content: String) -> Result<String, UiError> {
    let failed = |detail: String| UiError { code: "save_failed", detail };
    if name.contains(['/', '\\', ':']) {
        return Err(failed(name));
    }
    let path = app.path().download_dir().map_err(|e| failed(e.to_string()))?.join(name);
    std::fs::write(&path, content).map_err(|e| failed(e.to_string()))?;
    Ok(path.display().to_string())
}

/// macOS: системний запит пароля і доступ до /dev/bpf* для поточного користувача (діє до перезавантаження).
#[tauri::command(async)]
fn grant_capture_access() -> Result<(), UiError> {
    #[cfg(target_os = "macos")]
    {
        let failed = |detail: String| UiError { code: "no_permission", detail };
        let script = "do shell script \"chown $(stat -f %u /dev/console) /dev/bpf*\" with administrator privileges";
        let out = std::process::Command::new("/usr/bin/osascript").args(["-e", script]).output().map_err(|e| failed(e.to_string()))?;
        if !out.status.success() {
            return Err(failed(String::from_utf8_lossy(&out.stderr).into_owned()));
        }
    }
    Ok(())
}

pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(w) = app.get_webview_window("main") {
                let _ = w.unminimize();
                let _ = w.set_focus();
            }
        }))
        .plugin(tauri_plugin_opener::init())
        .manage(Engine::new())
        .invoke_handler(tauri::generate_handler![
            network, start_live, start_demo, stop, flow_features, model_info, save_report, grant_capture_access
        ])
        .build(tauri::generate_context!())
        .expect("не вдалося запустити застосунок")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                app.state::<Engine>().stop();
            }
        });
}
