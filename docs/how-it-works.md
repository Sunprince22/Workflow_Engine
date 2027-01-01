# How it works

Everything is saved in one database. The web server and the workers keep nothing important in memory, so any of them can stop at any moment.

## The life of a step

1. A step starts as **waiting**. When everything it needs is finished, it becomes **ready**.
2. A worker asks for work and gets the step. It is now **running**.
3. The worker saves the result. In the same change, the step becomes **done** and the next steps become ready. There is never a moment where one happened and the other didn't.

A step can also end as **skipped** (its check said no), **failed** or **cancelled**.

## What happens in a crash

A worker only borrows a step. The loan is called a **lease** and lasts 10 seconds unless it is renewed. A healthy worker renews it all the time. A dead one can't, so the step is given to someone else.

Sometimes a worker isn't dead, only slow. It may come back later with an old answer. Each time a step is handed out it gets a new number, called a **token**. An answer with an old number is ignored.

## Why a step can run twice

Think of a worker that takes a payment and crashes before it can save "paid". Nobody can tell from the outside whether the payment went through. The only safe choice is to run the step again.

So every step has a **key** that stays the same on every attempt. The task gives the key to the payment system, which sees it has been used and doesn't charge again. The demo does exactly this.

## Undoing

Some workflows should not be left half done. With `"on_failure": "undo"`, a failed run goes back through its steps, last one first, and runs the undo task of each.

- It waits for steps that are still being worked on. Undoing a payment while it is being taken would go wrong.
- It also undoes the step that failed. That step may have done its work before it broke.
- If an undo fails for good, the run stops as **undo failed**, because a person needs to look. They can fix the cause and press *Carry on*.

## Schedules

Every worker checks the clock once a second. Starting the run and moving the schedule to its next time are one change, so a time is used once even with many workers. If everything was switched off for a day, a schedule runs once afterwards, not once for each time it missed.

## Where the code is

| File in `workflow_engine` | What it does |
|---|---|
| `definition.py` | Checks a workflow before it is saved |
| `expressions.py` | Fills in values like `${input.price}` and does the checks |
| `database.py`, `migrations/` | Opens the database and brings old ones up to date |
| `workflows.py` | Saves workflows and their versions |
| `runs.py` | Starts, cancels and carries on runs |
| `queue.py` | Hands out steps and takes back results |
| `progress.py` | Decides what happens next, and undoes |
| `schedules.py`, `cron.py` | Starts workflows by the clock |
| `access.py` | Keys and roles |
| `worker.py` | The Python worker |
| `api.py`, `web/` | The API and the web page |
| `tasks/` | Ready-made tasks |
| `cli/` | The command line |

The Rust worker is in its own folder, `runner/`. It talks to the engine only through the API.
