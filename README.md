# Workflow Engine

Some jobs have many steps: check the order, take the payment, pack the box, send it. If the computer crashes in the middle, someone has to work out what already happened and what didn't. Get it wrong and a customer pays twice.

This engine keeps its place. Every step is saved, so if a worker dies, another one picks up from there.

The base is set up and working. The real work starts now: see [what comes next](docs/whats-next.md).

## See it work

You need Python 3.11 or newer.

```bash
pip install -e ".[dev]"
python -m workflow_engine demo            # crash after the payment: the customer still pays once
python -m workflow_engine demo --refund   # packing fails after the payment: the money goes back
```

## Use the web page

```bash
python -m workflow_engine add examples/order.json examples/sales_report.json
python -m workflow_engine serve
```

In a second terminal:

```bash
python -m workflow_engine worker --tasks examples.orders workflow_engine.tasks.files workflow_engine.tasks.data --files examples/files
```

Open http://localhost:8080 and start an `order`. For `sales_report`, use the input `{"file": "sales.csv"}`. Start more workers, stop one halfway, and watch what happens.

## What it does today

- Runs steps in order, and side by side when they don't depend on each other
- Runs a step only when a check passes, such as "insure it if the price is at least 100"
- Tries failed steps again, waiting longer each time
- Gives a step to another worker when the first one goes quiet, and ignores late answers from the old one
- Undoes finished steps when a run fails, last one first
- Carries on a failed run without repeating finished steps
- Starts workflows by the clock
- Keeps old runs on the version of the workflow they started with
- Has keys for three roles: viewer, worker and operator
- Lets workers on other computers, in any language, take steps over the web
- Has a second worker, written in Rust, that runs commands and really stops them when their time is up

## Learn more

- [How it works](docs/how-it-works.md): what keeps it correct when things crash
- [Writing workflows](docs/writing-workflows.md): every setting, with examples
- [Writing tasks](docs/writing-tasks.md): and the one rule that matters
- [The API](docs/api.md): including how to write a worker in another language
- [The Rust worker](docs/rust-runner.md): running commands as steps
- [Running it](docs/running-it.md): keys, backups, clearing out and speed
- [What comes next](docs/whats-next.md): known gaps and the plan

## Check it

```bash
cargo build --manifest-path runner/Cargo.toml
cargo test --manifest-path runner/Cargo.toml
pytest
```

The tests start real programs and kill them, so they take about a minute. Without Rust, `pytest` skips the tests for the Rust worker.

## Who wrote it

Claude, an AI coding tool, wrote this first version on 1 January 2027, at the owner's request.

## Licence

MIT. You can use, change and share it, as long as you keep the licence text. See [LICENSE](LICENSE).
