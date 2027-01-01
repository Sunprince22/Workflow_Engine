# Writing tasks

A task is a Python function with a name.

```python
from workflow_engine import task

@task("mail.welcome")
def welcome(data, ctx):
    send_mail(to=data["email"], text="Hello!", key=ctx.key)
    return {"sent": True}
```

- `data` is the input of the step.
- What you return is saved, and later steps can use it. It must fit in JSON and be smaller than 1 MB.
- If the function raises an error, the step is tried again.

Start a worker that knows your tasks:

```bash
python -m workflow_engine worker --tasks my_project.mail_tasks
```

## The one rule that matters

**A task must be safe to run twice.** A crash can land after the work and before the save, and then the step runs again.

`ctx.key` is the same on every attempt. Give it to the system you are calling, or keep it next to what you save. `examples/orders.py` uses it as the key of the payment, so a second try changes nothing.

`ctx.attempt` says which try this is.

## Undo tasks

An undo task gets three things:

- `data["input"]`: what the step was given
- `data["output"]`: what it returned, or `None` if it never finished
- `data["key"]`: the key the step used

It must be safe when the step did nothing at all, because a step that broke halfway is undone too.

## Ready-made tasks

| Task | Input | Gives back |
|---|---|---|
| `files.read_csv` | `path` | `rows`, `count` |
| `files.write_json` | `path`, `data` | `path` |
| `data.filter` | `rows`, `column`, `is`, `value` | `rows`, `count` |
| `data.totals` | `rows`, `group_by`, `add_up` | `totals`, `total` |
| `web.get_json` | `url` | `status`, `data` |

They live in `workflow_engine.tasks.files`, `.data` and `.web`.

File tasks can only use one folder, set with `--files`. The web task can only reach hosts listed in `WORKFLOW_WEB_HOSTS`, such as `api.example.com,localhost:9000`.
