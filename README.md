# Local Flavors

Distributed e-commerce platform for ordering dishes from several restaurants.
Project 2 of the Distributed Systems module: independent services for the catalog, orders,
simulated payment, stock, kitchen and production forecasting.

## Overview

A customer picks a restaurant and some dishes. The order travels through several independent
services: catalog verification, ingredient reservation, payment, kitchen ticket and stock deduction.
All services share one unified SQLite database but still communicate only through REST.

The forecasting service learns the hourly history of real orders per dish and estimates the
quantities to produce for the next hours, telling the kitchen what to prepare in advance. No
simulated data feeds the model.

## Architecture

Seven components, one per container:

| Service | Internal port | Responsibility | Tables |
| --- | --- | --- | --- |
| `gateway` | 8000 | Single entry point, UI aggregates, serves the frontend | - |
| `catalog` | 8001 | Restaurants, dishes, prices and recipes (ingredients per dish) | `restaurants`, `dishes` |
| `orders` | 8002 | Order orchestration (saga), step tracking | `orders` |
| `payments` | 8003 | Simulated payment, refund, decline simulation | `payments`, `settings` |
| `inventory` | 8004 | Ingredient stock, reservations, deduction after confirmation | `stock`, `reservations` |
| `kitchen` | 8005 | Preparation ticket queue and statuses | `tickets` |
| `prediction` | 8006 | Hourly demand forecast model per dish | `demand` |

The browser talks only to the gateway. The gateway stores nothing and implements no business rules:
it composes service responses for the interface. The database is unified, but each service still owns
its tables and inter-service communication stays REST.

Implemented compensations:

| Situation | Reaction |
| --- | --- |
| Insufficient ingredients | Order refused, no payment |
| Payment refused or payment service unavailable | Stock reservation released |
| Kitchen service unavailable | Payment refunded and stock released |
| Forecasting service unavailable | Order confirmed, step marked partial |

## Forecasting service

- Input: only real confirmed orders, sent by the orders service through `POST /observations`.
  Legacy simulated rows are deleted at startup and no artificial history is generated.
- Features: hour, day of week, weekend flag, previous hour demand, same hour yesterday, 24 hour average.
- Model: one `GradientBoostingRegressor` (scikit-learn) per dish once a dish has at least
  48 hours of real history, trained chronologically with an 85/15 split.
- Fallback: while a dish lacks enough history, the forecast uses its real hourly profile
  (average observed quantity for each hour). The interface shows whether a result comes from the
  model or the hourly profile.
- Output: forecast quantities for the next 6 hours, total per dish, share per dish, mean absolute
  error (MAE) and R2 measured on the validation period.
- Retraining: every new order marks the history as changed and the next forecast retrains the model
  on the available real data.

Forecasts act as a production plan: they show how many portions to prepare hour by hour and which
ingredients will be consumed. With no real order, the interface shows a waiting state instead of
inventing numbers.

## Running the project

Prerequisites: Docker and Docker Compose.

```bash
docker compose up -d --build
```

Then open http://127.0.0.1:8090

Useful commands:

```bash
docker compose ps
docker compose logs -f gateway
docker compose stop payments
docker compose start payments
docker compose down
docker compose down -v

```

## REST API

Gateway (`http://127.0.0.1:8090`):

| Method | Path | Description |
| --- | --- | --- |
| GET | `/api/health` | State of the seven services |
| GET | `/api/menu` | Restaurants, dishes, availability |
| GET | `/api/stock` | Available stock per ingredient |
| POST | `/api/orders` | Create an order (saga) |
| GET | `/api/orders` | Latest orders |
| GET | `/api/orders/{id}` | Order detail and steps |
| GET | `/api/kitchen` | Kitchen tickets and counters |
| PUT | `/api/kitchen/tickets/{id}/status` | Change a ticket status |
| GET | `/api/analytics` | Forecasts and model metrics |
| GET | `/api/overview` | Order and kitchen counters |
| POST | `/api/payments/simulate` | Arm a payment refusal |

Internal services:

| Service | Routes |
| --- | --- |
| catalog | `GET /restaurants`, `GET /dishes`, `GET /dishes?ids=`, `GET /dishes/{id}`, `GET /health` |
| orders | `POST /orders`, `GET /orders`, `GET /orders/{id}`, `GET /stats`, `PUT /orders/{id}/status`, `GET /health` |
| payments | `POST /payments`, `GET /payments/{order_id}`, `POST /payments/{order_id}/refund`, `POST /payments/simulate`, `GET /payments/stats`, `GET /health` |
| inventory | `GET /stock`, `POST /reserve`, `POST /commit`, `POST /release`, `GET /health` |
| kitchen | `GET /tickets`, `POST /tickets`, `PUT /tickets/{id}/status`, `GET /stats`, `GET /health` |
| prediction | `GET /forecast`, `GET /history`, `GET /model`, `POST /observations`, `GET /health` |

All routes are documented automatically by FastAPI at `/docs` on each service, for example
`docker compose exec catalog python -c "import urllib.request; print(urllib.request.urlopen('http://localhost:8001/docs').status)"`.

## Technical choices

- **Python and FastAPI**: input validation, automatic OpenAPI documentation, concise code.
- **REST between services**: module requirement, with timeouts and explicit handling of
  unavailability (`ServiceUnavailable`).
- **One unified SQLite database**: services share the same file and tables, but each service only
  reads and writes its own tables. WAL mode and the timeout in `shared/db.py` handle concurrent
  access; moving to PostgreSQL would mean replacing that layer.
- **Forecasting without simulated data**: the model consumes only real orders. An hourly profile
  takes over when history is too short, then gradient boosting gradually replaces that fallback once
  48 hours of real data are available.
- **Saga with compensation**: data consistency between stock, payment and kitchen cannot rely on a
  distributed transaction; compensation makes failures replayable and observable.
- **Frontend without a framework**: no build step, instant load, readable code for the presentation.
- **Docker Compose**: reproducible one-command startup, isolated network and a single public port.
