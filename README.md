# Workflow Engine

Some jobs have many steps: check the order, take the payment, pack the box, send it. If the computer crashes in the middle, someone has to work out what already happened and what didn't. Do it wrong and a customer pays twice.

This engine keeps its place. Every step is saved, so if a worker dies, another one picks up from there.

This is an early first version. It works, but it is small.

## See it work

You need Python 3.11 or newer.

```bash
pip install -e ".[dev]"
python -m workflow_engine demo
```

The demo takes a made-up order, kills the worker just after the payment goes through, and starts a new one. The order finishes, the charge step runs twice, and the customer is charged once.

## Use the web page

Run each of these in its own terminal:

```bash
python -m workflow_engine serve --example
python -m workflow_engine worker --tasks examples.orders
```

Open http://localhost:8080 and press **Start a run**. Start more workers if you like, and stop one halfway through to see what happens.

## What it does today

- Runs steps in order, and side by side when they don't depend on each other
- Passes the result of one step into the next
- Tries failed steps again, waiting longer each time
- Hands a step to another worker when the first one goes quiet
- Ignores a late answer from a worker that was already replaced
- Carries on a failed run without repeating the finished steps
- Keeps old runs on the version of the workflow they started with
- Refuses a broken workflow and says what to fix
- Shows each run live on a web page

## How it stays correct

| Idea | Plain meaning |
|---|---|
| Lease | A worker borrows a step for a short time. If it stops renewing, the step is free again. |
| Token | Each time a step is handed out it gets a new number. Answers with an old number are ignored. |
| Key | A step keeps one key across all its attempts, so a payment system can spot a repeat. |

**A step can run more than once.** No engine can prevent that when a crash lands between doing the work and saving it. Tasks that touch the outside world must use the key, as `examples/orders.py` does.

## Where things are

| File | What's inside |
|---|---|
| `workflow_engine/definition.py` | What a workflow looks like, and its checks |
| `workflow_engine/engine.py` | The engine and its database |
| `workflow_engine/worker.py` | The worker |
| `workflow_engine/api.py`, `web/` | The API and the web page |
| `examples/orders.py` | The made-up order |
| `tests/` | The tests: run `pytest` |

## What doesn't work yet

- It uses SQLite, so all the workers must be on one computer.
- There is no sign-in. Keep it on your own machine.
- The page shows workflows but can't edit them.
- There are no schedules, no "if this, then that" steps, and no way to undo finished steps.
- A step that runs over its time limit is given to another worker, but the first one isn't forced to stop.
- Old runs are never cleaned up.
- It has not been tested under heavy load.

## Who wrote it

Claude, an AI coding tool, wrote this first version on 1 January 2027, at the owner's request.
