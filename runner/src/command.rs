//! Running one command and collecting what it says.

use crate::client::Step;
use crate::settings::Task;
use crate::tree::Tree;
use serde_json::Value;
use std::io::{Read, Write};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::thread::{self, JoinHandle};

const MOST_OUTPUT: usize = 1_000_000;
const MOST_ERROR_TEXT: usize = 2_000;

pub struct Running {
    child: Child,
    tree: Tree,
    output: JoinHandle<Kept>,
    errors: JoinHandle<Kept>,
}

/// What a command wrote, up to a limit.
struct Kept {
    bytes: Vec<u8>,
    too_much: bool,
}

impl Running {
    /// The command gets the step's input as JSON on its standard input.
    pub fn start(task: &Task, step: &Step) -> Result<Self, String> {
        let mut command = Command::new(&task.command[0]);
        command
            .args(&task.command[1..])
            .env_remove("WORKFLOW_API_KEY") // commands have no business with our key
            .env("WORKFLOW_RUN_ID", &step.run_id)
            .env("WORKFLOW_STEP_ID", &step.step_id)
            .env("WORKFLOW_ATTEMPT", step.attempt.to_string())
            .env("WORKFLOW_KEY", &step.key)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        if let Some(folder) = &task.folder {
            command.current_dir(folder);
        }
        let (mut child, tree) = Tree::start(&mut command).map_err(|e| format!("could not start {}: {e}", task.command[0]))?;

        let mut stdin = child.stdin.take().expect("stdin was asked for above");
        let input = step.input.to_string();
        // On a thread of its own, because a command that never reads its input would block us.
        // A command that closes its input early is fine, so a failed write is not a problem.
        thread::spawn(move || drop(stdin.write_all(input.as_bytes())));
        let output = collect(child.stdout.take().expect("stdout was asked for above"), MOST_OUTPUT, false);
        let errors = collect(child.stderr.take().expect("stderr was asked for above"), MOST_ERROR_TEXT, true);
        Ok(Self { child, tree, output, errors })
    }

    pub fn finished(&mut self) -> Result<Option<ExitStatus>, String> {
        self.child.try_wait().map_err(|e| format!("lost track of the command: {e}"))
    }

    /// Stop the command and everything it started, and wait until it is gone.
    pub fn stop(mut self) {
        self.tree.kill();
        let _ = self.child.wait();
    }

    /// Turn what the finished command wrote into a result. Helpers it left running are stopped first.
    pub fn result(self, status: ExitStatus) -> Result<Value, String> {
        self.tree.kill();
        let output = self.output.join().map_err(|_| "could not read the output")?;
        let errors = self.errors.join().map_err(|_| "could not read the error text")?;
        if !status.success() {
            return Err(format!("{status}. {}", String::from_utf8_lossy(&errors.bytes).trim()));
        }
        if output.too_much {
            return Err(format!("the output is bigger than {MOST_OUTPUT} bytes. Put it in a file and write the file name instead"));
        }
        if output.bytes.trim_ascii().is_empty() {
            return Ok(Value::Null);
        }
        serde_json::from_slice(&output.bytes).map_err(|e| format!("the output is not valid JSON: {e}"))
    }
}

/// Read everything, so the command never gets stuck on a full pipe, but keep only part of it.
fn collect(mut from: impl Read + Send + 'static, most: usize, keep_the_end: bool) -> JoinHandle<Kept> {
    thread::spawn(move || {
        let (mut bytes, mut too_much, mut piece) = (Vec::new(), false, [0; 8192]);
        while let Ok(count @ 1..) = from.read(&mut piece) {
            bytes.extend_from_slice(&piece[..count]);
            if bytes.len() > most {
                too_much = true;
                if keep_the_end {
                    bytes.drain(..bytes.len() - most);
                } else {
                    bytes.truncate(most);
                }
            }
        }
        Kept { bytes, too_much }
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_part_of_a_long_text_is_kept() {
        let text: Vec<u8> = (0..20_000u32).map(|n| (n % 251) as u8).collect();
        let start = collect(std::io::Cursor::new(text.clone()), 100, false).join().unwrap();
        let end = collect(std::io::Cursor::new(text.clone()), 100, true).join().unwrap();
        assert!(start.too_much && end.too_much);
        assert_eq!((start.bytes.as_slice(), end.bytes.as_slice()), (&text[..100], &text[19_900..]));
        assert!(!collect(std::io::Cursor::new(vec![1; 100]), 100, false).join().unwrap().too_much);
    }
}
