"""A made-up online order. The shop keeps its own database, so we can check that nobody is charged twice."""
from __future__ import annotations

import os
import sqlite3
import time
from contextlib import closing

from workflow_engine import task

WORKFLOW = {
    "name": "order",
    "steps": [
        {"id": "check", "task": "orders.check", "input": {"item": "${input.item}", "price": "${input.price}"}},
        {"id": "reserve", "task": "orders.reserve", "needs": ["check"], "input": {"item": "${input.item}"}},
        {"id": "charge", "task": "orders.charge", "needs": ["check"], "input": {"amount": "${steps.check.output.total}"}},
        {"id": "pack", "task": "orders.pack", "needs": ["reserve", "charge"], "input": {"shelf": "${steps.reserve.output.shelf}"}},
        {"id": "invoice", "task": "orders.invoice", "needs": ["charge"], "input": {"payment": "${steps.charge.output.payment}"}},
        {"id": "ship", "task": "orders.ship", "needs": ["pack", "invoice"], "delay_seconds": 1},
    ],
}
SAMPLE_INPUT = {"item": "desk lamp", "price": 40}
PACE = float(os.environ.get("DEMO_PACE", "1"))


def shop() -> sqlite3.Connection:
    db = sqlite3.connect(os.environ.get("DEMO_SHOP", "data/shop.db"), timeout=15)
    db.execute("CREATE TABLE IF NOT EXISTS payments (key TEXT PRIMARY KEY, amount REAL NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS charge_calls (key TEXT NOT NULL)")
    return db


@task("orders.check")
def check(data, ctx):
    time.sleep(PACE)
    return {"total": round(data["price"] * 1.2, 2)}


@task("orders.reserve")
def reserve(data, ctx):
    time.sleep(PACE)
    return {"shelf": f"shelf for {data['item']}"}


@task("orders.charge")
def charge(data, ctx):
    # The payment goes through first, then there is a pause. A crash in that pause is the dangerous one:
    # the money has moved but the engine does not know. The unchanging key is what stops a second charge.
    with closing(shop()) as db, db:
        db.execute("INSERT INTO charge_calls VALUES (?)", (ctx.key,))
        db.execute("INSERT OR IGNORE INTO payments VALUES (?, ?)", (ctx.key, data["amount"]))
    time.sleep(PACE * 2)
    return {"payment": ctx.key, "amount": data["amount"]}


@task("orders.pack")
def pack(data, ctx):
    time.sleep(PACE)
    return {"box": f"packed from {data['shelf']}"}


@task("orders.invoice")
def invoice(data, ctx):
    time.sleep(PACE / 2)
    return {"invoice": f"INV-{data['payment'][:6]}"}


@task("orders.ship")
def ship(data, ctx):
    time.sleep(PACE)
    return {"shipped": True}
