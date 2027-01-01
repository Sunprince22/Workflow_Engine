# The API

Send and receive JSON. If any keys have been made, every call needs one:

```
Authorization: Bearer wfe_...
```

| Call | Who | What it does |
|---|---|---|
| `GET /api/health` | anyone | Says whether the engine is working |
| `GET /api/workflows` | viewer | Lists workflows |
| `POST /api/workflows` | operator | Saves a workflow |
| `POST /api/workflows/check` | viewer | Checks a workflow without saving it |
| `GET /api/runs` | viewer | Lists runs. Add `?status=failed` or `?workflow=order` to narrow it down. |
| `POST /api/runs` | operator | Starts a run: `workflow`, `input`, `request_key` |
| `GET /api/runs/{id}` | viewer | Shows one run and everything that happened |
| `POST /api/runs/{id}/cancel` | operator | Stops a run |
| `POST /api/runs/{id}/retry` | operator | Carries on a failed run |
| `GET /api/schedules` | viewer | Lists schedules |
| `POST /api/schedules` | operator | Adds one: `name`, `workflow`, `cron`, `input` |
| `DELETE /api/schedules/{name}` | operator | Removes one |
| `GET /api/stats` | viewer | How busy things are |

An operator can do everything.

`request_key` makes starting a run safe to repeat. If your connection drops and you send the same key again, you get the first run back instead of a second one.

When something is wrong, the answer has an `error` that says what to fix.

## A worker in any language

The [Rust worker](rust-runner.md) is a complete example. A worker needs four calls and a key with the `worker` role.

**1. Ask for a step**

`POST /api/work/claim` with `{"worker": "my-worker", "tasks": ["mail.welcome"], "lease_seconds": 10}`

An empty answer (204) means there is nothing to do. Otherwise you get `run_id`, `step_id`, `task`, `input`, `attempt`, `token`, `key` and `timeout_seconds`.

**2. Keep it while you work**

`POST /api/work/keep` with `run_id`, `step_id`, `attempt`, `token` and `lease_seconds`. Send this about three times in each lease. If the answer is `{"yours": false}`, stop working: the step belongs to someone else.

**3. Say it is done**

`POST /api/work/done` with the same four values and `output`.

**4. Or say it failed**

`POST /api/work/failed` with the same four values and `error`.

`{"saved": false}` means you were too late and another worker has the step.
