//! A worker for the Workflow Engine that runs commands.
//!
//! It asks the engine for a step, runs the matching command, and sends back the result.
//! Only commands listed in the settings file can run, whatever the engine asks for.

mod client;
mod command;
mod settings;
mod tree;
mod work;

use std::process::ExitCode;
use std::sync::atomic::AtomicBool;
#[cfg(unix)]
use std::sync::atomic::Ordering;
use std::thread;

static STOP: AtomicBool = AtomicBool::new(false);

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(problem) => {
            eprintln!("Problem: {problem}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), String> {
    let path = std::env::args().nth(1).ok_or("give a settings file: workflow-runner runner.json")?;
    let settings = settings::Settings::load(&path)?;
    let client = client::Client::new(&settings, std::env::var("WORKFLOW_API_KEY").ok());
    notice_stop_requests();

    eprintln!("{} is ready. It can do: {}", settings.name, settings.task_names().join(", "));
    thread::scope(|all| {
        let slots: Vec<_> = (0..settings.slots).map(|_| all.spawn(|| work::keep_working(&client, &settings, &STOP))).collect();
        // If one slot finds a problem that waiting cannot fix, such as a wrong key, every slot stops.
        slots.into_iter().map(|slot| slot.join().unwrap_or_else(|_| Err("a slot crashed".into()))).collect::<Result<Vec<_>, _>>()
    })?;
    Ok(())
}

/// On Linux and Mac, commands run in groups of their own, so they would outlive us. Catch the request to stop and end them first.
#[cfg(unix)]
fn notice_stop_requests() {
    extern "C" fn stop(_: libc::c_int) {
        STOP.store(true, Ordering::Relaxed);
    }
    let handler = stop as extern "C" fn(libc::c_int);
    for signal in [libc::SIGINT, libc::SIGTERM] {
        // SAFETY: the handler only sets a flag, which is allowed inside a signal handler.
        unsafe { libc::signal(signal, handler as libc::sighandler_t) };
    }
}

/// Windows ends the commands by itself when this program goes away. See tree.rs.
#[cfg(windows)]
fn notice_stop_requests() {}
