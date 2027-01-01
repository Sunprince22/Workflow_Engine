# The Rust worker

The worker in `runner/` is one small program written in Rust. It runs commands as steps, in any language, on any computer that can reach the engine.

It does one thing the Python worker can't: **it really stops a step when its time is up**, together with everything that step started.

## Try it

You need [Rust](https://rust-lang.org) 1.85 or newer, and Python for the example command.

```bash
cargo build --release --manifest-path runner/Cargo.toml
python -m workflow_engine add examples/count_words.json
python -m workflow_engine serve
```

In a second terminal:

```bash
runner/target/release/workflow-runner examples/runner/runner.json
```

In a third:

```bash
python -m workflow_engine start count_words --input '{"text": "one two three"}'
```

## Settings

```json
{
  "engine": "http://127.0.0.1:8080",
  "name": "my-runner",
  "slots": 2,
  "lease_seconds": 10,
  "tasks": {
    "text.count_words": {"command": ["python", "count_words.py"], "folder": "scripts"}
  }
}
```

| Setting | Default | Meaning |
|---|---|---|
| `engine` | | Where the engine is |
| `tasks` | | The commands that may run. Nothing else can, whatever the engine asks for. |
| `name` | `runner-` and a number | The name shown in the history |
| `slots` | 1 | How many steps to do at once |
| `lease_seconds` | 10 | How long the engine waits before it replaces a silent worker |
| `allow_plain_http` | false | See below |

If the engine uses keys, make one with the `worker` role and put it in `WORKFLOW_API_KEY`. Commands never get to see it.

## Writing a command

- The step's input arrives as JSON on standard input, in UTF-8.
- Write the result as JSON to standard output. Write nothing if there is no result.
- To fail, end with an exit code other than 0. The last part of the error text is saved with the step.
- `WORKFLOW_KEY` is the same on every attempt. Use it so that doing the work twice does no harm. `WORKFLOW_RUN_ID`, `WORKFLOW_STEP_ID` and `WORKFLOW_ATTEMPT` are there too.

On Windows, Python reads standard input in an old encoding. Use `sys.stdin.buffer`, as the example does.

## When a command is stopped

- It ran longer than `timeout_seconds`. The step fails and is tried again if it has attempts left.
- The run was cancelled.
- The engine could not be reached for a whole lease. Another worker may have the step by then, and two of them doing it at once would be worse.
- The worker itself was asked to stop.

Helpers that a command leaves running are stopped too, even when the command ends well.

On Windows this uses a "job", and on Linux and Mac a "process group".

## Limits

- It can't use HTTPS yet, so it refuses an engine on another computer unless `allow_plain_http` is true. Only do that on a private network or through a tunnel.
- On Linux and Mac, a program that deliberately moves itself to another group can escape. And if the worker is killed by force there (`kill -9`), its commands keep running.
