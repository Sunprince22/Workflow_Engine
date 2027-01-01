"""The tasks behind order.json. The made-up shop keeps its own database, so we can check that nobody is charged twice."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from workflow_engine import task

PACE = float(os.environ.get("DEMO_PACE", "1"))  # seconds of pretend work


def shop() -> sqlite3.Connection:
    path = Path(os.environ.get("DEMO_SHOP", "data/shop.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.execute("CREATE TABLE IF NOT EXISTS payments (key TEXT PRIMARY KEY, amount REAL NOT NULL, refunded INTEGER NOT NULL DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS reservations (key TEXT PRIMARY KEY, item TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS charge_calls (key TEXT NOT NULL)")
    return db


def change(sql: str, *values) -> None:
    with closing(shop()) as db, db:
        db.execute(sql, values)


@task("orders.check")
def check(data, ctx):
    if data["price"] <= 0:
        raise ValueError("the price must be more than zero")
    time.sleep(PACE)
    return {"total": round(data["price"] * 1.2, 2)}


@task("orders.reserve")
def reserve(data, ctx):
    change("INSERT OR IGNORE INTO reservations VALUES (?, ?)", ctx.key, data["item"])
    time.sleep(PACE)
    return {"reserved": data["item"]}


@task("orders.put_back")
def put_back(data, ctx):
    change("DELETE FROM reservations WHERE key = ?", data["key"])


@task("orders.charge")
def charge(data, ctx):
    # The payment goes through first, then there is a pause. A crash in that pause is the dangerous one:
    # the money has moved but the engine does not know. The key that never changes is what stops a second charge.
    change("INSERT INTO charge_calls VALUES (?)", ctx.key)
    change("INSERT OR IGNORE INTO payments (key, amount) VALUES (?, ?)", ctx.key, data["amount"])
    time.sleep(PACE * 2)
    return {"payment": ctx.key, "amount": data["amount"]}


@task("orders.refund")
def refund(data, ctx):
    # Safe to run twice, and safe when the payment never happened.
    change("UPDATE payments SET refunded = 1 WHERE key = ?", data["key"])


@task("orders.insure")
def insure(data, ctx):
    return {"insured_for": data["amount"]}


@task("orders.pack")
def pack(data, ctx):
    time.sleep(PACE)
    if data["item"] == "cracked vase":
        raise RuntimeError("it broke in the box")
    return {"packed": True}


@task("orders.invoice")
def invoice(data, ctx):
    return {"invoice": f"INV-{data['payment'][:6]}"}


@task("orders.ship")
def ship(data, ctx):
    time.sleep(PACE)
    return {"shipped": True}
