"""Reading and writing files, kept inside one folder."""
from __future__ import annotations

import csv
import json
import os
import uuid
from pathlib import Path

from ..worker import task

MAX_ROWS = 10_000


def inside_folder(name: str) -> Path:
    """Turn a file name into a path, and refuse anything that would leave the work folder."""
    folder = Path(os.environ.get("WORKFLOW_FILES", "data/files")).resolve()
    path = (folder / name).resolve()
    if path == folder or not path.is_relative_to(folder):
        raise ValueError(f"'{name}' is outside the work folder")
    return path


@task("files.read_csv")
def read_csv(data, ctx):
    """Input: path. Gives back the rows. Every value is text."""
    rows = []
    with inside_folder(data["path"]).open(newline="", encoding="utf-8-sig") as file:
        for row in csv.DictReader(file):
            if len(rows) == MAX_ROWS:
                raise ValueError(f"the file has more than {MAX_ROWS} rows")
            if None in row or None in row.values():
                raise ValueError(f"row {len(rows) + 1} does not have the same number of columns as the header")
            rows.append(row)
    return {"rows": rows, "count": len(rows)}


@task("files.write_json")
def write_json(data, ctx):
    """Input: path, data. Writes to a spare file first, so a crash never leaves half a file."""
    path = inside_folder(data["path"])
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}")
    try:
        spare.write_text(json.dumps(data["data"], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(spare, path)
    finally:
        spare.unlink(missing_ok=True)
    return {"path": data["path"]}
