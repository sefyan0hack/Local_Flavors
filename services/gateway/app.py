import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from shared.comm import ServiceUnavailable, call

SERVICES = ["catalog", "orders", "payments", "inventory", "kitchen", "prediction"]
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR") or Path(__file__).resolve().parents[2] / "frontend")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


app = FastAPI(title="API gateway", lifespan=lifespan)


@app.exception_handler(ServiceUnavailable)
async def handle_unavailable(request: Request, exc: ServiceUnavailable):
    return JSONResponse(
        status_code=503,
        content={"detail": f"Service {exc.service} is unavailable", "service": exc.service},
    )


@app.get("/api/health")
async def health():
    results = [{"service": "gateway", "status": "ok"}]
    for name in SERVICES:
        try:
            await call(name, "GET", "/health", timeout=2.0)
            results.append({"service": name, "status": "ok"})
        except ServiceUnavailable:
            results.append({"service": name, "status": "indisponible"})
    return {"services": results, "degraded": any(item["status"] != "ok" for item in results)}


@app.get("/api/menu")
async def menu():
    restaurants, dishes, stock = await asyncio.gather(
        call("catalog", "GET", "/restaurants"),
        call("catalog", "GET", "/dishes"),
        call("inventory", "GET", "/stock"),
    )
    levels = {row["ingredient"]: row["available"] for row in stock}
    for dish in dishes:
        limits = [levels.get(component["ingredient"], 0) // component["quantity"] for component in dish["recipe"]]
        dish["available_units"] = max(0, min(limits)) if limits else 0
        dish["available"] = dish["available_units"] > 0
    for restaurant in restaurants:
        restaurant["dishes"] = [dish for dish in dishes if dish["restaurant_id"] == restaurant["id"]]
    return {"restaurants": restaurants, "stock": stock}


@app.get("/api/stock")
async def stock():
    return await call("inventory", "GET", "/stock")


@app.get("/api/orders")
async def list_orders():
    return await call("orders", "GET", "/orders")


@app.get("/api/orders/stats")
async def order_stats():
    return await call("orders", "GET", "/stats")


@app.get("/api/orders/{order_id}")
async def get_order(order_id: str):
    try:
        return await call("orders", "GET", f"/orders/{order_id}")
    except ServiceUnavailable as exc:
        raise HTTPException(status_code=503, detail="Orders service unavailable") from exc


@app.post("/api/orders", status_code=201)
async def create_order(request: Request):
    body = await request.json()
    return await call("orders", "POST", "/orders", body, timeout=45.0)


@app.get("/api/kitchen")
async def kitchen():
    return await call("kitchen", "GET", "/tickets")


@app.put("/api/kitchen/tickets/{ticket_id}/status")
async def kitchen_status(ticket_id: str, request: Request):
    body = await request.json()
    return await call("kitchen", "PUT", f"/tickets/{ticket_id}/status", body)


@app.post("/api/payments/simulate")
async def simulate_payment(request: Request):
    body = await request.json()
    return await call("payments", "POST", "/payments/simulate", body)


@app.get("/api/analytics")
async def analytics(horizon: int = 6):
    return await call("prediction", "GET", f"/forecast?horizon={max(1, min(horizon, 12))}", timeout=60.0)


@app.get("/api/overview")
async def overview():
    orders = await call("orders", "GET", "/stats")
    kitchen_stats = await call("kitchen", "GET", "/stats")
    return {"orders": orders, "kitchen": kitchen_stats}


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


if FRONTEND_DIR.exists():
    app.mount("/", FrontendFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
