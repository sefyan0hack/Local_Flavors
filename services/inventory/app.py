import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI
from pydantic import BaseModel, Field

from shared import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock (
    ingredient TEXT PRIMARY KEY,
    quantity INTEGER NOT NULL,
    unit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY,
    items TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

STOCK = {
    "burger bun": 120,
    "fish fillet": 90,
    "tomato": 260,
    "lettuce": 210,
    "corn tortilla": 140,
    "shrimp": 100,
    "sauce": 200,
    "cheese": 180,
    "avocado": 8,
    "fish": 70,
    "cream": 90,
    "bread": 160,
    "quinoa": 60,
    "chickpeas": 80,
    "wheat tortilla": 130,
    "chicken": 170,
    "parmesan": 45,
    "orange": 40,
    "dough": 150,
    "mushroom": 70,
    "pasta": 120,
    "beef": 85,
    "mascarpone": 50,
    "coffee": 100,
    "biscuit": 60,
}


class StockItem(BaseModel):
    ingredient: str
    quantity: int = Field(gt=0)


class ReservationRequest(BaseModel):
    reservation_id: str
    items: list[StockItem]


class ReservationRef(BaseModel):
    reservation_id: str


def seed() -> None:
    db.script("inventory", SCHEMA)
    db.executemany(
        "inventory",
        "INSERT OR IGNORE INTO stock (ingredient, quantity, unit) VALUES (?, ?, ?)",
        [(name, quantity, "portion") for name, quantity in STOCK.items()],
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    yield


app = FastAPI(title="Inventory service", lifespan=lifespan)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def reserved_totals() -> dict[str, int]:
    totals: dict[str, int] = {}
    for row in db.query("inventory", "SELECT items FROM reservations WHERE status = 'active'"):
        for item in json.loads(row["items"]):
            totals[item["ingredient"]] = totals.get(item["ingredient"], 0) + item["quantity"]
    return totals


@app.get("/health")
def health():
    return {"status": "ok", "service": "inventory"}


@app.get("/stock")
def stock():
    reserved = reserved_totals()
    rows = db.query("inventory", "SELECT * FROM stock ORDER BY ingredient")
    return [
        {
            "ingredient": row["ingredient"],
            "quantity": row["quantity"],
            "unit": row["unit"],
            "reserved": reserved.get(row["ingredient"], 0),
            "available": row["quantity"] - reserved.get(row["ingredient"], 0),
        }
        for row in rows
    ]


@app.post("/reserve")
def reserve(payload: ReservationRequest):
    existing = db.query("inventory", "SELECT id FROM reservations WHERE id = ? AND status = 'active'", (payload.reservation_id,))
    if existing:
        return {"reservation_id": payload.reservation_id, "status": "reserve", "missing": []}

    reserved = reserved_totals()
    levels = {row["ingredient"]: row["quantity"] for row in db.query("inventory", "SELECT ingredient, quantity FROM stock")}
    missing = []
    for item in payload.items:
        available = levels.get(item.ingredient, 0) - reserved.get(item.ingredient, 0)
        if available < item.quantity:
            missing.append(item.ingredient)

    if missing:
        return {"reservation_id": payload.reservation_id, "status": "refuse", "missing": missing}

    db.execute(
        "inventory",
        "INSERT INTO reservations (id, items, status, created_at) VALUES (?, ?, 'active', ?)",
        (payload.reservation_id, json.dumps([item.model_dump() for item in payload.items]), now()),
    )
    return {"reservation_id": payload.reservation_id, "status": "reserve", "missing": []}


@app.post("/commit")
def commit(payload: ReservationRef):
    rows = db.query("inventory", "SELECT * FROM reservations WHERE id = ?", (payload.reservation_id,))
    if not rows:
        return {"reservation_id": payload.reservation_id, "status": "introuvable"}
    reservation = rows[0]
    if reservation["status"] != "active":
        return {"reservation_id": payload.reservation_id, "status": reservation["status"]}

    for item in json.loads(reservation["items"]):
        db.execute(
            "inventory",
            "UPDATE stock SET quantity = quantity - ? WHERE ingredient = ?",
            (item["quantity"], item["ingredient"]),
        )
    db.execute("inventory", "UPDATE reservations SET status = 'confirmee' WHERE id = ?", (payload.reservation_id,))
    return {"reservation_id": payload.reservation_id, "status": "confirmee"}


@app.post("/release")
def release(payload: ReservationRef):
    rows = db.query("inventory", "SELECT status FROM reservations WHERE id = ?", (payload.reservation_id,))
    if not rows:
        return {"reservation_id": payload.reservation_id, "status": "introuvable"}
    db.execute(
        "inventory",
        "UPDATE reservations SET status = 'liberee' WHERE id = ? AND status = 'active'",
        (payload.reservation_id,),
    )
    return {"reservation_id": payload.reservation_id, "status": "liberee"}
