import os
from typing import Any

import httpx

URLS = {
    "catalog": os.getenv("CATALOG_URL", "http://localhost:8001"),
    "orders": os.getenv("ORDERS_URL", "http://localhost:8002"),
    "payments": os.getenv("PAYMENTS_URL", "http://localhost:8003"),
    "inventory": os.getenv("INVENTORY_URL", "http://localhost:8004"),
    "kitchen": os.getenv("KITCHEN_URL", "http://localhost:8005"),
    "prediction": os.getenv("PREDICTION_URL", "http://localhost:8006"),
}


class ServiceUnavailable(Exception):
    def __init__(self, service: str, detail: str):
        self.service = service
        self.detail = detail
        super().__init__(f"{service}: {detail}")


async def call(service: str, method: str, path: str, payload: Any = None, timeout: float = 15.0) -> Any:
    url = URLS[service] + path
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(method, url, json=payload)
    except httpx.HTTPError as exc:
        raise ServiceUnavailable(service, str(exc)) from exc
    if response.status_code >= 400:
        raise ServiceUnavailable(service, f"statut {response.status_code}")
    return response.json()
