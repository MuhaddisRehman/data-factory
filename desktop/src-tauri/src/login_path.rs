//! Apps started from Finder, the Dock or some Linux launchers do not read `.zshrc` or `.bashrc`,
//! so they cannot find `claude`, `codex`, `gh`, `uv` or Homebrew tools. This asks the user's login
//! shell for its PATH once at start and hands it to the engine.

use std::env;
use std::io::Read;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

const START_MARKER: &str = "__WORKSHOP_PATH_START__";
const END_MARKER: &str = "__WORKSHOP_PATH_END__";
const SHELL_TIMEOUT: Duration = Duration::from_secs(3);
const POLL_INTERVAL: Duration = Duration::from_millis(25);

/// The PATH printed between the markers. Profile scripts may print anything around it.
pub fn extract_path(output: &str) -> Option<String> {
    let start = output.rfind(START_MARKER)? + START_MARKER.len();
    let length = output[start..].find(END_MARKER)?;
    let path = output[start..start + length].trim();
    (!path.is_empty()).then(|| path.to_string())
}

/// Folders added when the login shell cannot be asked, deduplicated against `inherited`.
pub fn with_usual_folders(inherited: &str, home: &str, separator: char) -> String {
    let mut folders: Vec<String> = inherited
        .split(separator)
        .filter(|folder| !folder.is_empty())
        .map(str::to_string)
        .collect();
    let usual = [
        "/opt/homebrew/bin".to_string(),
        "/usr/local/bin".to_string(),
        format!("{home}/.local/bin"),
        format!("{home}/.cargo/bin"),
    ];
    for folder in usual {
        if !folders.contains(&folder) {
            folders.push(folder);
        }
    }
    folders.join(&separator.to_string())
}

#[cfg(unix)]
fn ask_login_shell() -> Option<String> {
    let shell = env::var("SHELL").unwrap_or_else(|_| "/bin/sh".to_string());
    let script = format!("printf '%s%s%s' '{START_MARKER}' \"$PATH\" '{END_MARKER}'");
    let mut child = Command::new(shell)
        .args(["-ilc", &script])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let deadline = Instant::now() + SHELL_TIMEOUT;
    loop {
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) if Instant::now() < deadline => std::thread::sleep(POLL_INTERVAL),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
    let mut output = String::new();
    child.stdout.take()?.read_to_string(&mut output).ok()?;
    extract_path(&output)
}

/// The PATH the engine should use.
pub fn resolved_path() -> String {
    let inherited = env::var("PATH").unwrap_or_default();
    #[cfg(unix)]
    {
        if let Some(path) = ask_login_shell() {
            return path;
        }
        let home = env::var("HOME").unwrap_or_default();
        with_usual_folders(&inherited, &home, ':')
    }
    #[cfg(not(unix))]
    {
        inherited // Windows GUI apps already get the user's PATH
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finds_the_path_between_markers_despite_profile_noise() {
        let output = format!("Welcome!\n{START_MARKER}/usr/bin:/bin{END_MARKER}\nbye");
        assert_eq!(extract_path(&output).as_deref(), Some("/usr/bin:/bin"));
    }

    #[test]
    fn no_markers_means_no_path() {
        assert_eq!(extract_path("just noise"), None);
        assert_eq!(extract_path(&format!("{START_MARKER}{END_MARKER}")), None);
    }

    #[test]
    fn adds_usual_folders_once() {
        let path = with_usual_folders("/usr/bin:/usr/local/bin", "/home/me", ':');
        assert_eq!(
            path,
            "/usr/bin:/usr/local/bin:/opt/homebrew/bin:/home/me/.local/bin:/home/me/.cargo/bin"
        );
    }

    #[cfg(unix)]
    #[test]
    fn asks_a_real_shell() {
        std::env::set_var("SHELL", "/bin/sh");
        assert!(ask_login_shell().is_some_and(|path| !path.is_empty()));
    }
}
