//! Talking to the engine.

use crate::settings::Settings;
use serde::Deserialize;
use serde_json::{json, Value};
use std::time::Duration;

/// A step that was handed to us.
#[derive(Debug, Deserialize)]
pub struct Step {
    pub run_id: String,
    pub step_id: String,
    pub task: String,
    pub input: Value,
    pub attempt: u32,
    pub token: i64,
    pub key: String,
    pub timeout_seconds: f64,
}

#[derive(Debug)]
pub enum Trouble {
    /// Could not reach the engine, or it is having a bad moment. Worth trying again.
    Away(String),
    /// The engine said no. Asking again will not help.
    Refused(String),
}

pub struct Client {
    agent: ureq::Agent,
    engine: String,
    key: Option<String>,
    worker: String,
    lease_seconds: f64,
}

impl Client {
    pub fn new(settings: &Settings, key: Option<String>) -> Self {
        // Shorter than the lease, so one slow call cannot use up all of it.
        let patience = Duration::from_secs_f64((settings.lease_seconds / 3.0).min(5.0));
        let agent = ureq::Agent::config_builder()
            .timeout_global(Some(patience))
            .http_status_as_error(false)
            .max_redirects(0) // the key must only ever go to the engine
            .max_redirects_will_error(false)
            .proxy(None)
            .build()
            .into();
        Self { agent, engine: settings.engine.clone(), key, worker: settings.name.clone(), lease_seconds: settings.lease_seconds }
    }

    fn post(&self, path: &str, body: Value) -> Result<Option<Value>, Trouble> {
        let mut request = self.agent.post(format!("{}/api/work/{path}", self.engine));
        if let Some(key) = &self.key {
            request = request.header("authorization", format!("Bearer {key}"));
        }
        let mut answer = request.send_json(body).map_err(|e| Trouble::Away(e.to_string()))?;
        match answer.status().as_u16() {
            204 => Ok(None),
            200..=299 => answer.body_mut().read_json().map(Some).map_err(|e| Trouble::Away(e.to_string())),
            status => {
                let said: Value = answer.body_mut().read_json().unwrap_or_default();
                let text = format!("the engine said {status}: {}", said["error"].as_str().unwrap_or("no reason given"));
                Err(if status >= 500 || status == 429 { Trouble::Away(text) } else { Trouble::Refused(text) })
            }
        }
    }

    pub fn claim(&self, tasks: &[&str]) -> Result<Option<Step>, Trouble> {
        let answer = self.post("claim", json!({"worker": self.worker, "tasks": tasks, "lease_seconds": self.lease_seconds}))?;
        answer.map(|a| serde_json::from_value(a).map_err(|e| Trouble::Refused(format!("the engine sent a step we cannot read: {e}")))).transpose()
    }

    /// Renew the lease. False means the step now belongs to someone else.
    pub fn keep(&self, step: &Step) -> Result<bool, Trouble> {
        let answer = self.post("keep", with(step, "lease_seconds", json!(self.lease_seconds)))?;
        Ok(answer.is_some_and(|a| a["yours"] == true))
    }

    /// Send the result. False means it came too late and was ignored.
    pub fn report(&self, step: &Step, result: &Result<Value, String>) -> Result<bool, Trouble> {
        let answer = match result {
            Ok(output) => self.post("done", with(step, "output", output.clone())),
            Err(error) => self.post("failed", with(step, "error", json!(error))),
        }?;
        Ok(answer.is_some_and(|a| a["saved"] == true))
    }
}

fn with(step: &Step, name: &str, value: Value) -> Value {
    let mut body = json!({"run_id": step.run_id, "step_id": step.step_id, "attempt": step.attempt, "token": step.token});
    body[name] = value;
    body
}
