# Running it

## Opening it to other computers

By default only your own computer can reach the web page, and no key is needed. Before you open it up, make a key. The engine refuses to start without one.

```bash
python -m workflow_engine key add me --role operator
python -m workflow_engine serve --host 0.0.0.0
```

The key is shown once. Only a fingerprint of it is saved.

The engine does not encrypt the connection. Put it behind a web server that does HTTPS, or anyone on the network can read the key.

| Role | Can |
|---|---|
| `viewer` | Look at everything |
| `worker` | Take steps and send back results, nothing else |
| `operator` | Do everything |

## Commands

```bash
python -m workflow_engine start order --input '{"item": "lamp", "price": 40}'
python -m workflow_engine runs --status failed
python -m workflow_engine show RUN_ID
python -m workflow_engine retry RUN_ID
python -m workflow_engine schedule add weekday_report sales_report "0 9 * * 1-5" --input '{"file": "sales.csv"}'
python -m workflow_engine stats
```

Use `--db` before the command to choose another database file. Schedule times are in UTC.

## Backups

Everything is in one SQLite database. Don't copy the file while the engine is running, because the newest changes sit in a second file next to it. Ask SQLite for a proper copy:

```bash
sqlite3 data/engine.db ".backup backup.db"
```

## Clearing out

Runs are kept until you delete them. This can't be undone:

```bash
python -m workflow_engine cleanup --days 30
```

Runs that went wrong are kept unless you add `--include-problems`.

## Speed

`python scripts/benchmark.py` measures how many empty steps the engine finishes each second. On the Windows laptop it was built on:

| Workers | Steps a second |
|---|---|
| 1 | 129 |
| 2 | 107 |
| 4 | 123 |

More workers don't make empty steps faster, because SQLite lets one program write at a time. They do help when steps take real time, such as calling a website.

These numbers come from one short run, so expect yours to differ.
