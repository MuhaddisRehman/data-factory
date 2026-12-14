//! Starts the Python engine, reads its handshake, restarts it if it crashes, and stops it on quit.
//!
//! The engine prints one line, `WORKSHOP-ENGINE {"port": ..., "token": ...}`, on stdout. The port
//! and token reach the page through `engine_status` and the `engine-status` event, never through
//! HTML. We hold the engine's stdin open: when it closes, because we quit or were killed, the
//! engine shuts itself down.

use std::io::{BufRead, BufReader, Read};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter};

pub const STATUS_EVENT: &str = "engine-status";
const HANDSHAKE_PREFIX: &str = "WORKSHOP-ENGINE ";
const HANDSHAKE_TIMEOUT: Duration = Duration::from_secs(90); // a first `uv run` may sync packages
const MAX_RESTARTS: u32 = 5;
const HEALTHY_RUN: Duration = Duration::from_secs(60); // after this long, a crash starts the count again
const QUIT_WAIT: Duration = Duration::from_secs(12);
const POLL_INTERVAL: Duration = Duration::from_millis(200);
const DEV_SERVER_ORIGIN: &str = "http://localhost:1420";

#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct EngineAddress {
    pub port: u16,
    pub token: String,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum EngineStatus {
    Starting,
    Ready { address: EngineAddress },
    Restarting { attempt: u32 },
    Failed { message: String },
}

/// The address in a handshake line, or None for any other line.
pub fn parse_handshake(line: &str) -> Option<EngineAddress> {
    serde_json::from_str(line.trim().strip_prefix(HANDSHAKE_PREFIX)?).ok()
}

/// How long to wait before restart `attempt` (1-based): 1, 2, 4, 8, 16 s, at most 30 s.
pub fn restart_delay(attempt: u32) -> Duration {
    Duration::from_secs((1u64 << attempt.saturating_sub(1).min(5)).min(30))
}

pub struct Engine {
    status: Mutex<EngineStatus>,
    child: Mutex<Option<Child>>,
    stdin: Mutex<Option<ChildStdin>>,
    is_quitting: AtomicBool,
}

impl Engine {
    pub fn new() -> Arc<Self> {
        Arc::new(Self {
            status: Mutex::new(EngineStatus::Starting),
            child: Mutex::new(None),
            stdin: Mutex::new(None),
            is_quitting: AtomicBool::new(false),
        })
    }

    pub fn status(&self) -> EngineStatus {
        self.status.lock().expect("status lock").clone()
    }

    fn set_status(&self, app: &AppHandle, status: EngineStatus) {
        *self.status.lock().expect("status lock") = status.clone();
        let _ = app.emit(STATUS_EVENT, status);
    }

    /// Runs on its own thread for the life of the app. `path` is the PATH the engine gets.
    pub fn supervise(self: Arc<Self>, app: AppHandle, path: &str) {
        let mut attempt = 0;
        while !self.is_quitting.load(Ordering::SeqCst) {
            let started = Instant::now();
            match self.run_once(&app, path) {
                Ok(()) if self.is_quitting.load(Ordering::SeqCst) => return,
                Ok(()) => eprintln!("[workshop] the engine exited"),
                Err(message) => eprintln!("[workshop] the engine failed: {message}"),
            }
            if started.elapsed() >= HEALTHY_RUN {
                attempt = 0;
            }
            attempt += 1;
            if attempt > MAX_RESTARTS {
                let message = "it kept stopping; see the log in the terminal".to_string();
                self.set_status(&app, EngineStatus::Failed { message });
                return;
            }
            self.set_status(&app, EngineStatus::Restarting { attempt });
            thread::sleep(restart_delay(attempt));
        }
    }

    /// Starts the engine and waits until it exits.
    fn run_once(&self, app: &AppHandle, path: &str) -> Result<(), String> {
        let mut child = engine_command(path)
            .spawn()
            .map_err(|error| format!("could not start it: {error}"))?;
        let stdout = child.stdout.take().ok_or("no stdout")?;
        let stderr = child.stderr.take().ok_or("no stderr")?;
        *self.stdin.lock().expect("stdin lock") = child.stdin.take();
        *self.child.lock().expect("child lock") = Some(child);

        let (handshake_sender, handshake_receiver) = mpsc::channel();
        thread::spawn(move || read_stdout(stdout, handshake_sender));
        thread::spawn(move || copy_to_log(stderr));
        match handshake_receiver.recv_timeout(HANDSHAKE_TIMEOUT) {
            Ok(address) => self.set_status(app, EngineStatus::Ready { address }),
            Err(_) => {
                self.kill();
                return Err("no handshake".to_string());
            }
        }
        loop {
            let mut guard = self.child.lock().expect("child lock");
            match guard.as_mut().map(Child::try_wait) {
                Some(Ok(None)) => {}
                _ => {
                    *guard = None;
                    return Ok(());
                }
            }
            drop(guard);
            thread::sleep(POLL_INTERVAL);
        }
    }

    fn kill(&self) {
        if let Some(mut child) = self.child.lock().expect("child lock").take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }

    /// Closes the engine's stdin so it stops claiming and exits; kills it if it takes too long.
    pub fn shut_down(&self) {
        self.is_quitting.store(true, Ordering::SeqCst);
        drop(self.stdin.lock().expect("stdin lock").take());
        let deadline = Instant::now() + QUIT_WAIT;
        while Instant::now() < deadline {
            let mut guard = self.child.lock().expect("child lock");
            match guard.as_mut().map(Child::try_wait) {
                Some(Ok(None)) => {}
                _ => return,
            }
            drop(guard);
            thread::sleep(POLL_INTERVAL);
        }
        self.kill();
    }
}

fn read_stdout(stdout: impl Read, handshake: mpsc::Sender<EngineAddress>) {
    let mut is_waiting = true;
    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
        if is_waiting {
            if let Some(address) = parse_handshake(&line) {
                let _ = handshake.send(address);
                is_waiting = false;
                continue;
            }
        }
        eprintln!("[engine] {line}"); // never the handshake, which carries the token
    }
}

fn copy_to_log(stderr: impl Read) {
    for line in BufReader::new(stderr).lines().map_while(Result::ok) {
        eprintln!("[engine] {line}");
    }
}

/// This repository's root, for development builds.
fn repository_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../..")
}

/// The engine to start. `WORKSHOP_ENGINE` overrides it (split on spaces, run with no shell).
/// Development builds run this repository's engine over a demo project; release builds run the
/// bundled engine next to the app (its layout is chosen by the M0 packaging spike).
fn engine_command(path: &str) -> Command {
    let mut command = if let Ok(custom) = std::env::var("WORKSHOP_ENGINE") {
        let mut parts = custom.split_whitespace();
        let mut command = Command::new(parts.next().unwrap_or("data-factory"));
        command.args(parts);
        command
    } else if cfg!(debug_assertions) {
        let root = repository_root();
        let mut command = Command::new("uv");
        command
            .args(["run", "--project"])
            .arg(&root)
            .args([
                "data-factory",
                "serve",
                "--demo",
                "--allow-origin",
                DEV_SERVER_ORIGIN,
            ])
            .current_dir(&root);
        command
    } else {
        let folder = std::env::current_exe()
            .ok()
            .and_then(|exe| exe.parent().map(PathBuf::from))
            .unwrap_or_default();
        let mut command = Command::new(folder.join("factory-engine"));
        command.arg("serve");
        command
    };
    command
        .env("PATH", path)
        .env("PYTHONUNBUFFERED", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_the_handshake_line() {
        let line = r#"WORKSHOP-ENGINE {"port": 4321, "token": "abc"}"#;
        let expected = EngineAddress {
            port: 4321,
            token: "abc".to_string(),
        };
        assert_eq!(parse_handshake(line), Some(expected));
    }

    #[test]
    fn ignores_other_lines() {
        assert_eq!(parse_handshake("Building a throwaway copy"), None);
        assert_eq!(parse_handshake("WORKSHOP-ENGINE not json"), None);
    }

    #[test]
    fn restarts_back_off_up_to_thirty_seconds() {
        let delays: Vec<u64> = (1..=7)
            .map(|attempt| restart_delay(attempt).as_secs())
            .collect();
        assert_eq!(delays, vec![1, 2, 4, 8, 16, 30, 30]);
    }

    #[test]
    fn status_serialises_the_way_the_page_reads_it() {
        let ready = EngineStatus::Ready {
            address: EngineAddress {
                port: 1,
                token: "t".into(),
            },
        };
        let json = serde_json::to_value(ready).unwrap();
        assert_eq!(json["kind"], "ready");
        assert_eq!(json["address"]["port"], 1);
    }
}
