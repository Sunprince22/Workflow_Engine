//! The loop each slot runs: take a step, do it, send the result, repeat.

use crate::client::{Client, Step, Trouble};
use crate::command::Running;
use crate::settings::Settings;
use serde_json::Value;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::{Duration, Instant};

const NOTHING_TO_DO: Duration = Duration::from_millis(500);
const LOOK_AGAIN: Duration = Duration::from_millis(20);
const LONGEST_WAIT: Duration = Duration::from_secs(10);

pub fn keep_working(client: &Client, settings: &Settings, stop: &AtomicBool) -> Result<(), String> {
    let tasks = settings.task_names();
    let mut wait = NOTHING_TO_DO;
    while !stop.load(Ordering::Relaxed) {
        let asked = Instant::now();
        match client.claim(&tasks) {
            Ok(Some(step)) => {
                wait = NOTHING_TO_DO;
                if let Some(result) = do_step(client, settings, &step, asked, stop) {
                    send(client, settings, &step, result);
                }
            }
            Ok(None) => {
                wait = NOTHING_TO_DO;
                pause(wait, stop);
            }
            Err(Trouble::Away(why)) => {
                eprintln!("Cannot reach the engine, trying again in {} s: {why}", wait.as_secs_f32());
                pause(wait, stop);
                wait = (wait * 2).min(LONGEST_WAIT);
            }
            Err(Trouble::Refused(why)) => {
                stop.store(true, Ordering::Relaxed);
                return Err(why);
            }
        }
    }
    Ok(())
}

/// Run the command for a step. Nothing comes back if the step is no longer ours.
fn do_step(client: &Client, settings: &Settings, step: &Step, asked: Instant, stop: &AtomicBool) -> Option<Result<Value, String>> {
    let name = format!("{}:{}", step.run_id, step.step_id);
    let Some(task) = settings.tasks.get(&step.task) else {
        return Some(Err(format!("this runner has no command for {}", step.task)));
    };
    let started = Instant::now();
    let limit = Duration::try_from_secs_f64(step.timeout_seconds).unwrap_or(Duration::MAX);
    let lease = Duration::from_secs_f64(settings.lease_seconds);
    let mut running = match Running::start(task, step) {
        Ok(running) => running,
        Err(why) => return Some(Err(why)),
    };
    // Counted from before each call, so we never think we hold a step longer than the engine does.
    let (mut renewed, mut next_renewal) = (asked, asked + lease / 3);
    loop {
        match running.finished() {
            Ok(Some(status)) => return Some(running.result(status)),
            Ok(None) => {}
            Err(why) => {
                running.stop();
                return Some(Err(why));
            }
        }
        let now = Instant::now();
        if now - started >= limit {
            running.stop();
            return Some(Err(format!("stopped, because it ran longer than {} seconds", step.timeout_seconds)));
        }
        if stop.load(Ordering::Relaxed) {
            running.stop();
            return Some(Err("the runner was switched off".into()));
        }
        if now >= next_renewal {
            match client.keep(step) {
                Ok(true) => (renewed, next_renewal) = (now, now + lease / 3),
                Ok(false) | Err(Trouble::Refused(_)) => {
                    running.stop();
                    eprintln!("{name} was given to another worker, so it was stopped here");
                    return None;
                }
                Err(Trouble::Away(_)) => next_renewal = Instant::now() + lease / 10,
            }
        }
        if renewed.elapsed() >= lease {
            // Another worker may have the step by now. Two of them working on it at once is worse than stopping.
            running.stop();
            eprintln!("{name} was stopped, because the engine could not be reached");
            return None;
        }
        thread::sleep(LOOK_AGAIN);
    }
}

/// Send the result, and keep trying for as long as the step can still be ours.
fn send(client: &Client, settings: &Settings, step: &Step, result: Result<Value, String>) {
    let end = Instant::now() + Duration::from_secs_f64(settings.lease_seconds);
    let mut result = result;
    loop {
        match client.report(step, &result) {
            Ok(true) => return,
            Ok(false) => return eprintln!("{}:{} came too late, so the result was ignored", step.run_id, step.step_id),
            // The engine did not accept the result itself, so say that the step failed and why.
            Err(Trouble::Refused(why)) if result.is_ok() => result = Err(why),
            Err(Trouble::Away(_)) if Instant::now() < end => thread::sleep(NOTHING_TO_DO),
            Err(Trouble::Away(why) | Trouble::Refused(why)) => return eprintln!("could not send a result: {why}"),
        }
    }
}

/// Wait, but notice quickly when we are asked to stop.
fn pause(time: Duration, stop: &AtomicBool) {
    let end = Instant::now() + time;
    while Instant::now() < end && !stop.load(Ordering::Relaxed) {
        thread::sleep(Duration::from_millis(50));
    }
}
