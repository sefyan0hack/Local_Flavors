import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from shared import db
from shared.comm import ServiceUnavailable, call

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    restaurant_id INTEGER NOT NULL,
    restaurant_name TEXT NOT NULL,
    items TEXT NOT NULL,
    total DOUBLE PRECISION NOT NULL,
    status TEXT NOT NULL,
    steps TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class OrderItem(BaseModel):
    dish_id: int
    quantity: int = Field(ge=1, le=20)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=2, max_length=60)
    restaurant_id: int
    items: list[OrderItem] = Field(min_length=1)
    payment_method: str = "carte"


class StatusUpdate(BaseModel):
    status: str


def seed() -> None:
    db.script("orders", SCHEMA)


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    yield


app = FastAPI(title="Orders service", lifespan=lifespan)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def serialize(row: dict) -> dict:
    return {**row, "items": json.loads(row["items"]), "steps": json.loads(row["steps"])}


def fetch(order_id: str) -> dict:
    rows = db.query("orders", "SELECT * FROM orders WHERE id = ?", (order_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Order not found")
    return serialize(rows[0])


def record(order_id: str, payload: OrderCreate, restaurant_name: str, lines: list, total: float, status: str, steps: list, created_at: str) -> dict:
    db.execute(
        "orders",
        "INSERT INTO orders (id, customer_name, restaurant_id, restaurant_name, items, total, status, steps, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            order_id,
            payload.customer_name,
            payload.restaurant_id,
            restaurant_name,
            json.dumps(lines),
            total,
            status,
            json.dumps(steps),
            created_at,
        ),
    )
    return fetch(order_id)


async def release_stock(order_id: str) -> None:
    try:
        await call("inventory", "POST", "/release", {"reservation_id": order_id})
    except ServiceUnavailable:
        return


@app.get("/health")
def health():
    return {"status": "ok", "service": "orders"}


@app.get("/stats")
def stats():
    rows = db.query("orders", "SELECT status, COUNT(*) AS total, COALESCE(SUM(total), 0) AS amount FROM orders GROUP BY status")
    orders = db.query("orders", "SELECT COUNT(*) AS total, COALESCE(SUM(total), 0) AS amount, COALESCE(AVG(total), 0) AS average FROM orders")
    return {
        "total_orders": orders[0]["total"],
        "revenue": round(orders[0]["amount"], 2),
        "average_basket": round(orders[0]["average"], 2),
        "by_status": rows,
    }


@app.get("/orders")
def list_orders(limit: int = 25):
    rows = db.query("orders", "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,))
    return [serialize(row) for row in rows]


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    return fetch(order_id)


@app.put("/orders/{order_id}/status")
def update_status(order_id: str, payload: StatusUpdate):
    if payload.status not in ["confirmee", "refusee", "echouee", "livree"]:
        raise HTTPException(status_code=400, detail="Unknown status")
    fetch(order_id)
    db.execute("orders", "UPDATE orders SET status = ? WHERE id = ?", (payload.status, order_id))
    return fetch(order_id)


@app.post("/orders", status_code=201)
async def create_order(payload: OrderCreate):
    order_id = uuid4().hex[:10]
    created_at = now()

    dish_ids = ",".join(str(item.dish_id) for item in payload.items)
    try:
        dishes = await call("catalog", "GET", f"/dishes?ids={dish_ids}")
    except ServiceUnavailable as exc:
        raise HTTPException(status_code=503, detail="Catalog unavailable: order cannot be placed") from exc

    catalog = {dish["id"]: dish for dish in dishes}
    lines = []
    demand: dict[str, int] = {}
    total = 0.0
    restaurant_name = ""

    for item in payload.items:
        dish = catalog.get(item.dish_id)
        if dish is None:
            raise HTTPException(status_code=400, detail=f"Dish {item.dish_id} not found")
        if dish["restaurant_id"] != payload.restaurant_id:
            raise HTTPException(status_code=400, detail="All dishes must come from the same restaurant")
        restaurant_name = dish["restaurant_name"]
        lines.append(
            {
                "dish_id": dish["id"],
                "name": dish["name"],
                "quantity": item.quantity,
                "unit_price": dish["price"],
                "prep_minutes": dish["prep_minutes"],
                "line_total": round(dish["price"] * item.quantity, 2),
            }
        )
        total = round(total + dish["price"] * item.quantity, 2)
        for component in dish["recipe"]:
            demand[component["ingredient"]] = demand.get(component["ingredient"], 0) + component["quantity"] * item.quantity

    steps = [
        {
            "name": "Cart validation",
            "status": "termine",
            "detail": f"{len(lines)} item(s) verified against the catalog",
        }
    ]

    try:
        reservation = await call(
            "inventory",
            "POST",
            "/reserve",
            {
                "reservation_id": order_id,
                "items": [{"ingredient": name, "quantity": quantity} for name, quantity in demand.items()],
            },
        )
    except ServiceUnavailable:
        steps.append({"name": "Stock reservation", "status": "echec", "detail": "Inventory service unavailable"})
        return record(order_id, payload, restaurant_name, lines, total, "echouee", steps, created_at)

    if reservation["status"] != "reserve":
        steps.append(
            {
                "name": "Stock reservation",
                "status": "refuse",
                "detail": "Missing ingredients: " + ", ".join(reservation["missing"]),
            }
        )
        return record(order_id, payload, restaurant_name, lines, total, "refusee", steps, created_at)

    steps.append(
        {
            "name": "Stock reservation",
            "status": "termine",
            "detail": f"{len(demand)} ingredient(s) reserved for order {order_id}",
        }
    )

    try:
        payment = await call(
            "payments",
            "POST",
            "/payments",
            {"order_id": order_id, "amount": total, "method": payload.payment_method},
        )
    except ServiceUnavailable:
        await release_stock(order_id)
        steps.append({"name": "Payment", "status": "echec", "detail": "Payment service unavailable"})
        steps.append({"name": "Compensation", "status": "termine", "detail": "Stock reservation released"})
        return record(order_id, payload, restaurant_name, lines, total, "echouee", steps, created_at)

    if payment["status"] != "approuve":
        await release_stock(order_id)
        steps.append({"name": "Payment", "status": "refuse", "detail": payment["reason"]})
        steps.append({"name": "Compensation", "status": "termine", "detail": "Stock reservation released"})
        return record(order_id, payload, restaurant_name, lines, total, "refusee", steps, created_at)

    steps.append({"name": "Payment", "status": "termine", "detail": f"Transaction {payment['id']} approved"})

    try:
        ticket = await call(
            "kitchen",
            "POST",
            "/tickets",
            {
                "order_id": order_id,
                "customer_name": payload.customer_name,
                "restaurant_name": restaurant_name,
                "items": [
                    {"name": line["name"], "quantity": line["quantity"], "prep_minutes": line["prep_minutes"]}
                    for line in lines
                ],
            },
        )
    except ServiceUnavailable:
        try:
            await call("payments", "POST", f"/payments/{order_id}/refund", {})
        except ServiceUnavailable:
            pass
        await release_stock(order_id)
        steps.append({"name": "Kitchen ticket", "status": "echec", "detail": "Kitchen service unavailable"})
        steps.append({"name": "Compensation", "status": "termine", "detail": "Payment refunded and stock released"})
        return record(order_id, payload, restaurant_name, lines, total, "echouee", steps, created_at)

    steps.append({"name": "Kitchen ticket", "status": "termine", "detail": f"Ticket {ticket['id']} transmis en cuisine"})

    try:
        await call("inventory", "POST", "/commit", {"reservation_id": order_id})
        steps.append({"name": "Stock confirmation", "status": "termine", "detail": "Ingredients deducted from stock"})
    except ServiceUnavailable:
        steps.append(
            {
                "name": "Stock confirmation",
                "status": "partiel",
                "detail": "Deduction not confirmed, the reservation stays active",
            }
        )

    try:
        await call(
            "prediction",
            "POST",
            "/observations",
            {
                "occurred_at": created_at,
                "items": [
                    {"dish_id": line["dish_id"], "dish_name": line["name"], "quantity": line["quantity"]}
                    for line in lines
                ],
            },
        )
        steps.append({"name": "Forecast history", "status": "termine", "detail": "Demand sent to the forecasting service"})
    except ServiceUnavailable:
        steps.append({"name": "Forecast history", "status": "partiel", "detail": "Demand not recorded for forecasting"})

    return record(order_id, payload, restaurant_name, lines, total, "confirmee", steps, created_at)
