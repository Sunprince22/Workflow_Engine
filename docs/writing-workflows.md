# Writing workflows

A workflow is a JSON file with a name and a list of steps.

```json
{
  "name": "order",
  "on_failure": "undo",
  "steps": [
    {"id": "charge", "task": "orders.charge", "undo": "orders.refund", "input": {"amount": "${input.price}"}},
    {"id": "insure", "task": "orders.insure", "needs": ["charge"], "when": {"left": "${input.price}", "is": "at_least", "right": 100}},
    {"id": "ship", "task": "orders.ship", "needs": ["charge", "insure"], "input": {"payment": "${steps.charge.output.payment}"}}
  ]
}
```

Check a file before you save it:

```bash
python -m workflow_engine check my_workflow.json
python -m workflow_engine add my_workflow.json
```

## Settings for the workflow

| Setting | Meaning |
|---|---|
| `name` | Letters, numbers, `-` and `_` |
| `steps` | 1 to 500 steps |
| `on_failure` | `stop` (the default) leaves things as they are. `undo` takes back finished steps. |

## Settings for a step

| Setting | Default | Meaning |
|---|---|---|
| `id` | | The name of the step |
| `task` | | Which task to run |
| `needs` | none | Steps that must finish first |
| `input` | `{}` | What the task is given |
| `when` | always | Run only if this check passes |
| `undo` | none | The task that takes this step back |
| `max_attempts` | 3 | How many tries in total |
| `backoff_seconds` | 1 | The pause after the first failure. It doubles each time, up to an hour. |
| `timeout_seconds` | 300 | After this, the step is given to another worker |
| `delay_seconds` | 0 | Wait this long before starting |

## Using values

- `${input.price}` is a value the run was started with.
- `${steps.charge.output.payment}` is part of an earlier step's result. The step must wait for it, directly or through another step.

A reference has to be the whole value. `"Order ${input.id}"` is not filled in.

## Checks

`when` has a `left`, an `is` and a `right`. For `is`, use one of `equal`, `not_equal`, `more_than`, `at_least`, `less_than`, `at_most` or `one_of`.

A skipped step counts as finished, so the steps after it still run. If everything a step needs was skipped, that step is skipped too. The result of a skipped step is empty (`null`).

## Changing a workflow

Saving a changed workflow makes a new version. New runs use it. Runs that are already going stay on the version they started with.
