//! The settings file: where the engine is, and which commands may run.

use serde::Deserialize;
use std::collections::BTreeMap;
use std::path::PathBuf;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Settings {
    /// Where the engine is, such as http://127.0.0.1:8080
    pub engine: String,
    #[serde(default = "default_name")]
    pub name: String,
    /// How many steps to do at the same time
    #[serde(default = "default_slots")]
    pub slots: usize,
    #[serde(default = "default_lease")]
    pub lease_seconds: f64,
    /// Says it is fine to send the key without encryption to another computer
    #[serde(default)]
    pub allow_plain_http: bool,
    pub tasks: BTreeMap<String, Task>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Task {
    /// The program and its arguments. No shell is used, so nothing in the input can turn into a command.
    pub command: Vec<String>,
    /// The folder to run it in
    pub folder: Option<PathBuf>,
}

fn default_name() -> String {
    format!("runner-{}", std::process::id())
}

fn default_slots() -> usize {
    1
}

fn default_lease() -> f64 {
    10.0
}

impl Settings {
    pub fn load(path: &str) -> Result<Self, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("cannot read {path}: {e}"))?;
        Self::parse(&text).map_err(|e| format!("{path}: {e}"))
    }

    fn parse(text: &str) -> Result<Self, String> {
        let mut settings: Self = serde_json::from_str(text).map_err(|e| e.to_string())?;
        settings.engine.truncate(settings.engine.trim_end_matches('/').len());
        let address = settings.engine.strip_prefix("http://").ok_or("engine must start with http:// (https is not supported yet)")?;
        if address.contains(['/', '@', '?', '#']) {
            return Err("engine must be only a host and a port, such as http://127.0.0.1:8080".into());
        }
        if !is_this_computer(address) && !settings.allow_plain_http {
            return Err("the engine is on another computer, and the key would be sent without encryption. Use a private network or a tunnel, then set allow_plain_http to true".into());
        }
        if settings.tasks.is_empty() || settings.tasks.values().any(|t| t.command.first().is_none_or(String::is_empty)) {
            return Err("list at least one task, each with a command".into());
        }
        if !(1..=64).contains(&settings.slots) {
            return Err("slots must be from 1 to 64".into());
        }
        if !(1.0..=3600.0).contains(&settings.lease_seconds) {
            return Err("lease_seconds must be from 1 to 3600".into());
        }
        Ok(settings)
    }

    pub fn task_names(&self) -> Vec<&str> {
        self.tasks.keys().map(String::as_str).collect()
    }
}

fn is_this_computer(address: &str) -> bool {
    let host = match address.strip_prefix('[') {
        Some(rest) => rest.split(']').next().unwrap_or_default(),
        None => address.split(':').next().unwrap_or_default(),
    };
    host == "localhost" || host.parse::<std::net::IpAddr>().is_ok_and(|ip| ip.is_loopback())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn with(engine: &str, more: &str) -> Result<Settings, String> {
        Settings::parse(&format!(r#"{{"engine": "{engine}", "tasks": {{"t": {{"command": ["echo"]}}}}{more}}}"#))
    }

    #[test]
    fn good_settings_get_defaults() {
        let settings = with("http://127.0.0.1:8080/", "").unwrap();
        assert_eq!((settings.engine.as_str(), settings.slots, settings.lease_seconds), ("http://127.0.0.1:8080", 1, 10.0));
        assert_eq!(settings.task_names(), ["t"]);
    }

    #[test]
    fn this_computer_needs_no_encryption_but_others_do() {
        for engine in ["http://localhost:1", "http://[::1]:1", "http://127.9.9.9"] {
            assert!(with(engine, "").is_ok(), "{engine}");
        }
        for engine in ["http://example.com", "http://localhost.example.com:1", "http://10.0.0.5:1", "http://127.0.0.1.example.com"] {
            assert!(with(engine, "").unwrap_err().contains("another computer"), "{engine}");
            assert!(with(engine, r#", "allow_plain_http": true"#).is_ok(), "{engine}");
        }
    }

    #[test]
    fn broken_settings_are_refused() {
        for (engine, more) in [
            ("https://localhost", ""),
            ("http://localhost@example.com", ""),
            ("http://localhost/path", ""),
            ("http://localhost", r#", "slots": 0"#),
            ("http://localhost", r#", "lease_seconds": 0.5"#),
            ("http://localhost", r#", "colour": "red""#),
        ] {
            assert!(with(engine, more).is_err(), "{engine} {more}");
        }
        assert!(Settings::parse(r#"{"engine": "http://localhost", "tasks": {}}"#).is_err());
        assert!(Settings::parse(r#"{"engine": "http://localhost", "tasks": {"t": {"command": []}}}"#).is_err());
    }
}
