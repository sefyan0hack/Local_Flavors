import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from shared import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_name TEXT NOT NULL,
    restaurant_name TEXT NOT NULL,
    items TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

STATUSES = ["en_attente", "en_preparation", "prete", "servie"]


class TicketItem(BaseModel):
    name: str
    quantity: int = Field(gt=0)
    prep_minutes: int = Field(ge=0)


class TicketRequest(BaseModel):
    order_id: str
    customer_name: str
    restaurant_name: str
    items: list[TicketItem]


class StatusRequest(BaseModel):
    status: str


def seed() -> None:
    db.script("kitchen", SCHEMA)


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    yield


app = FastAPI(title="Kitchen service", lifespan=lifespan)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def serialize(row: dict) -> dict:
    items = json.loads(row["items"])
    return {
        **row,
        "items": items,
        "total_items": sum(item["quantity"] for item in items),
        "estimated_minutes": max([item["prep_minutes"] for item in items] or [0]) + sum(item["quantity"] for item in items),
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "kitchen"}


@app.get("/stats")
def stats():
    rows = db.query("kitchen", "SELECT status, COUNT(*) AS total FROM tickets GROUP BY status")
    counts = {status: 0 for status in STATUSES}
    for row in rows:
        counts[row["status"]] = row["total"]
    return {"counts": counts, "open_tickets": counts["en_attente"] + counts["en_preparation"]}


@app.get("/tickets")
def list_tickets():
    tickets = [serialize(row) for row in db.query("kitchen", "SELECT * FROM tickets ORDER BY created_at")]
    return {"tickets": tickets, "stats": stats(), "statuses": STATUSES}


@app.post("/tickets")
def create_ticket(payload: TicketRequest):
    ticket_id = "K-" + uuid4().hex[:6].upper()
    moment = now()
    db.execute(
        "kitchen",
        "INSERT INTO tickets (id, order_id, customer_name, restaurant_name, items, status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            ticket_id,
            payload.order_id,
            payload.customer_name,
            payload.restaurant_name,
            json.dumps([item.model_dump() for item in payload.items]),
            "en_attente",
            moment,
            moment,
        ),
    )
    rows = db.query("kitchen", "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    return serialize(rows[0])


@app.put("/tickets/{ticket_id}/status")
def update_status(ticket_id: str, payload: StatusRequest):
    if payload.status not in STATUSES:
        raise HTTPException(status_code=400, detail="Unknown status")
    rows = db.query("kitchen", "SELECT id FROM tickets WHERE id = ?", (ticket_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Ticket not found")
    db.execute("kitchen", "UPDATE tickets SET status = ?, updated_at = ? WHERE id = ?", (payload.status, now(), ticket_id))
    updated = db.query("kitchen", "SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    return serialize(updated[0])
