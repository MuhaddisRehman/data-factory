//! The Workshop desktop shell: a window, plus the engine it starts and looks after.

mod engine;
mod login_path;
mod updates;

use std::sync::Arc;
use std::thread;

use engine::{Engine, EngineStatus};
use tauri::{Manager, RunEvent};

#[tauri::command]
fn engine_status(engine: tauri::State<'_, Arc<Engine>>) -> EngineStatus {
    engine.status()
}

pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .invoke_handler(tauri::generate_handler![engine_status])
        .setup(|app| {
            let engine = Engine::new();
            app.manage(Arc::clone(&engine));
            let handle = app.handle().clone();
            // Asking the login shell can take a moment, so it happens off the window's thread.
            thread::spawn(move || engine.supervise(handle, &login_path::resolved_path()));
            updates::check_on_launch(app.handle());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("the window could not be created");
    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(engine) = handle.try_state::<Arc<Engine>>() {
                engine.shut_down();
            }
        }
    });
}
