import os
import random
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI
from pydantic import BaseModel, Field

from shared import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    amount DOUBLE PRECISION NOT NULL,
    method TEXT NOT NULL,
    status TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

DECLINE_RATE = float(os.getenv("PAYMENT_DECLINE_RATE", "0"))


class PaymentRequest(BaseModel):
    order_id: str
    amount: float = Field(gt=0)
    method: str = "carte"


class SimulateRequest(BaseModel):
    decline_next: bool


def seed() -> None:
    db.script("payments", SCHEMA)
    existing = db.query("payments", "SELECT key FROM settings WHERE key = 'decline_next'")
    if not existing:
        db.execute("payments", "INSERT INTO settings (key, value) VALUES ('decline_next', '0')")


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    yield


app = FastAPI(title="Payments service", lifespan=lifespan)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def flag() -> bool:
    rows = db.query("payments", "SELECT value FROM settings WHERE key = 'decline_next'")
    return bool(rows) and rows[0]["value"] == "1"


def set_flag(enabled: bool) -> None:
    db.execute("payments", "UPDATE settings SET value = ? WHERE key = 'decline_next'", ("1" if enabled else "0",))


@app.get("/health")
def health():
    return {"status": "ok", "service": "payments"}


@app.get("/payments")
def list_payments():
    return db.query("payments", "SELECT * FROM payments ORDER BY created_at DESC LIMIT 50")


@app.get("/payments/stats")
def stats():
    rows = db.query("payments", "SELECT status, COUNT(*) AS total, COALESCE(SUM(amount), 0) AS amount FROM payments GROUP BY status")
    return {"by_status": rows, "decline_rate": DECLINE_RATE}


@app.get("/payments/{order_id}")
def get_payment(order_id: str):
    rows = db.query("payments", "SELECT * FROM payments WHERE order_id = ? ORDER BY created_at DESC", (order_id,))
    return rows[0] if rows else {"order_id": order_id, "status": "introuvable"}


@app.post("/payments/simulate")
def simulate(payload: SimulateRequest):
    set_flag(payload.decline_next)
    return {"decline_next": payload.decline_next}


@app.post("/payments")
def create_payment(payload: PaymentRequest):
    existing = db.query("payments", "SELECT * FROM payments WHERE order_id = ? AND status = 'approuve'", (payload.order_id,))
    if existing:
        return existing[0]

    declined = flag() or (DECLINE_RATE > 0 and random.random() < DECLINE_RATE)
    if declined:
        set_flag(False)

    payment = {
        "id": "PAY-" + uuid4().hex[:8].upper(),
        "order_id": payload.order_id,
        "amount": round(payload.amount, 2),
        "method": payload.method,
        "status": "refuse" if declined else "approuve",
        "reason": "Card declined by the bank" if declined else "Transaction approved",
        "created_at": now(),
    }
    db.execute(
        "payments",
        "INSERT INTO payments (id, order_id, amount, method, status, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (payment["id"], payment["order_id"], payment["amount"], payment["method"], payment["status"], payment["reason"], payment["created_at"]),
    )
    return payment


@app.post("/payments/{order_id}/refund")
def refund(order_id: str):
    rows = db.query("payments", "SELECT * FROM payments WHERE order_id = ? AND status = 'approuve'", (order_id,))
    if not rows:
        return {"order_id": order_id, "status": "aucun_paiement"}
    db.execute("payments", "UPDATE payments SET status = 'rembourse' WHERE id = ?", (rows[0]["id"],))
    return {"order_id": order_id, "status": "rembourse", "payment_id": rows[0]["id"]}
