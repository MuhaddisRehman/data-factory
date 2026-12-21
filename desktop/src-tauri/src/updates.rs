//! Keeps Handoff up to date: on launch, asks GitHub Releases whether a newer build is out and, if
//! the person agrees, downloads it, checks its signature, installs it and starts the new version.
//!
//! The update manifest (`latest.json`) and the signed installers come from the release workflow
//! (see `.github/workflows/desktop.yml` and `desktop/engine/updater_release.py`). Only release
//! builds made from a version tag carry both the updater's public key and the address to check.
//! Any other build (a development build, or a pull-request build signed with a throwaway key)
//! never checks.

use std::sync::Arc;

use serde_json::Value;
use tauri::{AppHandle, Manager};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::engine::Engine;

const MAIN_WINDOW: &str = "main";
const APP_NAME: &str = "Handoff";
const RELEASES_PAGE: &str = "https://github.com/MuhaddisRehman/data-factory/releases";

/// Whether this build can check for updates: it names an endpoint and carries a public key.
pub fn is_configured(updater_config: Option<&Value>) -> bool {
    let Some(config) = updater_config else {
        return false;
    };
    let has_key = config
        .get("pubkey")
        .and_then(Value::as_str)
        .is_some_and(|key| !key.trim().is_empty());
    let has_endpoint = config
        .get("endpoints")
        .and_then(Value::as_array)
        .is_some_and(|endpoints| !endpoints.is_empty());
    has_key && has_endpoint
}

/// The question the person is asked when a newer version is out.
pub fn offer_text(current_version: &str, new_version: &str) -> String {
    format!(
        "{APP_NAME} {new_version} is available. You have {current_version}.\n\n\
         Install it now? {APP_NAME} closes, updates and opens again. \
         Agents that are working are stopped first."
    )
}

/// The window title while the update downloads.
pub fn progress_title(downloaded: u64, total: Option<u64>) -> String {
    match total {
        Some(total) if total > 0 => {
            let percent = (downloaded.saturating_mul(100) / total).min(100);
            format!("{APP_NAME}: downloading the update ({percent}%)")
        }
        _ => format!("{APP_NAME}: downloading the update"),
    }
}

/// What the person is told when an update could not be installed.
pub fn failure_text(error: &str) -> String {
    format!(
        "The update could not be installed: {error}\n\n\
         You can download the newest version from {RELEASES_PAGE}"
    )
}

/// Checks for an update in the background. Called once, at launch.
pub fn check_on_launch(app: &AppHandle) {
    let updater_config = app.config().plugins.0.get("updater").cloned();
    if cfg!(debug_assertions) || !is_configured(updater_config.as_ref()) {
        return;
    }
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        match find_update(&app).await {
            Ok(Some(update)) => offer(&app, update).await,
            Ok(None) => {}
            // No network, or GitHub is down: the person can still work, so only the log hears.
            Err(error) => eprintln!("[workshop] could not check for updates: {error}"),
        }
    });
}

async fn find_update(app: &AppHandle) -> tauri_plugin_updater::Result<Option<Update>> {
    app.updater()?.check().await
}

async fn offer(app: &AppHandle, update: Update) {
    let question = offer_text(&update.current_version, &update.version);
    let dialog = app.dialog().clone();
    // The dialog waits for an answer, so it runs off the async runtime's threads.
    let wants_it = tauri::async_runtime::spawn_blocking(move || {
        dialog
            .message(question)
            .title(format!("{APP_NAME} update"))
            .kind(MessageDialogKind::Info)
            .buttons(MessageDialogButtons::OkCancelCustom(
                "Install and restart".into(),
                "Later".into(),
            ))
            .blocking_show()
    })
    .await
    .unwrap_or(false);
    if wants_it {
        install(app, update).await;
    }
}

async fn install(app: &AppHandle, update: Update) {
    let window = app.get_webview_window(MAIN_WINDOW);
    let mut downloaded: u64 = 0;
    let bytes = update
        .download(
            |chunk, total| {
                downloaded += chunk as u64;
                if let Some(window) = &window {
                    let _ = window.set_title(&progress_title(downloaded, total));
                }
            },
            || {},
        )
        .await;
    if let Some(window) = &window {
        let _ = window.set_title(APP_NAME);
    }
    let bytes = match bytes {
        Ok(bytes) => bytes,
        Err(error) => {
            // Nothing has changed yet, so Handoff carries on as it was.
            show_failure(app, &error.to_string()).await;
            return;
        }
    };

    // The engine runs from the folder the installer replaces, so it stops first. On Windows the
    // installer then takes over and opens the new version itself; elsewhere we start it.
    if let Some(engine) = app.try_state::<Arc<Engine>>() {
        engine.shut_down();
    }
    if let Err(error) = update.install(bytes) {
        show_failure(app, &error.to_string()).await;
    }
    // Starts the new version, or after a failure this version again, with a fresh engine.
    app.restart();
}

async fn show_failure(app: &AppHandle, error: &str) {
    eprintln!("[workshop] the update failed: {error}");
    let dialog = app.dialog().clone();
    let text = failure_text(error);
    let _ = tauri::async_runtime::spawn_blocking(move || {
        dialog
            .message(text)
            .title(format!("{APP_NAME} update"))
            .kind(MessageDialogKind::Error)
            .blocking_show()
    })
    .await;
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn a_build_with_a_key_and_an_endpoint_checks() {
        let config =
            json!({"pubkey": "dW50cnVzdGVk", "endpoints": ["https://example.com/latest.json"]});
        assert!(is_configured(Some(&config)));
    }

    #[test]
    fn a_build_without_a_key_never_checks() {
        let config = json!({"pubkey": "  ", "endpoints": ["https://example.com/latest.json"]});
        assert!(!is_configured(Some(&config)));
        assert!(!is_configured(None));
    }

    #[test]
    fn a_build_without_an_endpoint_never_checks() {
        assert!(!is_configured(Some(
            &json!({"pubkey": "dW50cnVzdGVk", "endpoints": []})
        )));
        assert!(!is_configured(Some(&json!({"pubkey": "dW50cnVzdGVk"}))));
    }

    #[test]
    fn the_offer_names_both_versions() {
        let text = offer_text("0.1.0-alpha.3", "0.1.0-alpha.4");
        assert!(text.starts_with("Handoff 0.1.0-alpha.4 is available. You have 0.1.0-alpha.3."));
    }

    #[test]
    fn progress_shows_a_percentage_when_the_size_is_known() {
        assert_eq!(
            progress_title(512, Some(1024)),
            "Handoff: downloading the update (50%)"
        );
        assert_eq!(
            progress_title(4096, Some(1024)),
            "Handoff: downloading the update (100%)"
        );
        assert_eq!(progress_title(512, None), "Handoff: downloading the update");
        assert_eq!(
            progress_title(512, Some(0)),
            "Handoff: downloading the update"
        );
    }

    #[test]
    fn a_failure_points_to_the_releases_page() {
        assert!(failure_text("signature mismatch").contains(RELEASES_PAGE));
    }
}
