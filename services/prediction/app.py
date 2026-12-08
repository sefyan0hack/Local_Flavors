from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from threading import Lock

import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel, Field

from shared import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS demand (
    dish_id INTEGER NOT NULL,
    dish_name TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    occurred_at TEXT NOT NULL,
    source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS demand_dish ON demand (dish_id);
CREATE INDEX IF NOT EXISTS demand_time ON demand (occurred_at);
"""

MIN_MODEL_HOURS = 48
REAL_SOURCES = ("reel", "real")
STATE = {
    "models": {},
    "profiles": {},
    "start": None,
    "names": {},
    "series": {},
    "errors": {},
    "metrics": {},
    "dirty": True,
    "initialized": False,
}
LOCK = Lock()


class Observation(BaseModel):
    dish_id: int
    dish_name: str
    quantity: int = Field(ge=1)


class ObservationBatch(BaseModel):
    items: list[Observation] = Field(min_length=1)
    occurred_at: datetime | None = None


def hour_floor(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def parse(moment: str) -> datetime:
    value = datetime.fromisoformat(moment)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def load_series():
    rows = db.query(
        "prediction",
        "SELECT dish_id, dish_name, quantity, occurred_at FROM demand WHERE source IN (?, ?) ORDER BY occurred_at ASC",
        REAL_SOURCES,
    )
    if not rows:
        return None

    records = []
    for row in rows:
        try:
            records.append((row, parse(row["occurred_at"])))
        except ValueError:
            continue
    if not records:
        return None

    moments = [moment for _, moment in records]
    start = hour_floor(min(moments))
    end = hour_floor(max(moments))
    length = int((end - start).total_seconds() // 3600) + 1
    names = {}
    grouped = {}
    for row, moment in records:
        names[row["dish_id"]] = row["dish_name"]
        grouped.setdefault(row["dish_id"], []).append((row, moment))

    series = {}
    coverage = {}
    for dish_id, entries in grouped.items():
        values = np.zeros(length, dtype=float)
        for row, moment in entries:
            index = int((moment - start).total_seconds() // 3600)
            if 0 <= index < length:
                values[index] += float(row["quantity"])
        series[dish_id] = values
        first = hour_floor(min(moment for _, moment in entries))
        last = hour_floor(max(moment for _, moment in entries))
        coverage[dish_id] = int((last - first).total_seconds() // 3600) + 1

    return start, names, series, coverage, grouped


def features_at(values: np.ndarray, start: datetime, index: int) -> list[float]:
    moment = start + timedelta(hours=index)
    window = values[max(0, index - 24):index]
    return [
        float(moment.hour),
        float(moment.weekday()),
        1.0 if moment.weekday() >= 4 else 0.0,
        float(values[index - 1]),
        float(values[index - 24]),
        float(window.mean()),
    ]


def build_profile(entries) -> dict:
    buckets = {}
    for row, moment in entries:
        key = (moment.date().isoformat(), moment.hour)
        buckets[key] = buckets.get(key, 0.0) + float(row["quantity"])
    if not buckets:
        return None

    hourly_values = [[] for _ in range(24)]
    for (_, hour), quantity in buckets.items():
        hourly_values[hour].append(quantity)
    all_values = list(buckets.values())
    overall = float(np.mean(all_values))
    hourly = [
        float(np.mean(items)) if items else overall
        for items in hourly_values
    ]
    return {"hourly": hourly, "overall": overall, "samples": len(all_values)}


def profile_forecast(profile: dict, now: datetime, horizon: int) -> list[float]:
    values = []
    for step in range(1, horizon + 1):
        moment = now + timedelta(hours=step)
        values.append(round(max(0.0, profile["hourly"][moment.hour]), 1))
    return values


def extend_to_now(values: np.ndarray, start: datetime, now: datetime) -> np.ndarray:
    last = start + timedelta(hours=len(values) - 1)
    gap = int((now - last).total_seconds() // 3600)
    if gap > 0:
        return np.concatenate([values, np.zeros(gap, dtype=float)])
    return values


def train_locked() -> None:
    loaded = load_series()
    if loaded is None:
        STATE["models"] = {}
        STATE["profiles"] = {}
        STATE["start"] = None
        STATE["names"] = {}
        STATE["series"] = {}
        STATE["errors"] = {}
        STATE["metrics"] = {
            "status": "waiting_for_real_data",
            "message": "No real order recorded yet.",
            "algorithm": "No model",
            "features": [],
            "mae": None,
            "r2": None,
            "samples": 0,
            "modeled_dishes": 0,
            "profile_dishes": 0,
            "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        STATE["dirty"] = False
        STATE["initialized"] = True
        return

    start, names, series, coverage, grouped = loaded
    models = {}
    profiles = {}
    errors = {}
    scores = []
    samples = 0

    for dish_id, values in series.items():
        profile = build_profile(grouped[dish_id])
        if profile is not None:
            profiles[dish_id] = profile

        if coverage.get(dish_id, 0) < MIN_MODEL_HOURS:
            continue

        from sklearn.ensemble import GradientBoostingRegressor
        from sklearn.metrics import mean_absolute_error, r2_score

        rows = np.array([
            features_at(values, start, index)
            for index in range(24, len(values))
        ])
        targets = values[24:]
        if len(rows) < 2:
            continue

        split = int(len(rows) * 0.85)
        split = max(1, min(split, len(rows) - 1))
        model = GradientBoostingRegressor(
            n_estimators=60,
            max_depth=3,
            learning_rate=0.08,
            random_state=0,
        )
        model.fit(rows[:split], targets[:split])
        holdout = model.predict(rows[split:])
        error = float(mean_absolute_error(targets[split:], holdout))
        score = float(r2_score(targets[split:], holdout))
        models[dish_id] = model
        errors[dish_id] = error
        if np.isfinite(score):
            scores.append(score)
        samples += split

    finite_errors = [value for value in errors.values() if np.isfinite(value)]
    finite_scores = [value for value in scores if np.isfinite(value)]
    if models:
        status = "trained"
        message = "Model trained on real orders."
    elif profiles:
        status = "profile_only"
        message = "Not enough history to train the model. Forecasts use real hourly averages."
    else:
        status = "waiting_for_real_data"
        message = "No real order recorded yet."

    STATE["models"] = models
    STATE["profiles"] = profiles
    STATE["start"] = start
    STATE["names"] = names
    STATE["series"] = series
    STATE["errors"] = errors
    STATE["metrics"] = {
        "status": status,
        "message": message,
        "algorithm": "GradientBoostingRegressor" if models else "Real hourly profile",
        "features": [
            "hour",
            "day of week",
            "weekend",
            "previous hour demand",
            "same hour yesterday",
            "24 hour average",
        ],
        "mae": round(float(np.mean(finite_errors)), 2) if finite_errors else None,
        "r2": round(float(np.mean(finite_scores)), 3) if finite_scores else None,
        "samples": samples,
        "modeled_dishes": len(models),
        "profile_dishes": len(profiles),
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    STATE["dirty"] = False
    STATE["initialized"] = True


def ensure_state() -> dict:
    with LOCK:
        if not STATE["initialized"] or STATE["dirty"]:
            train_locked()
        return {
            "models": dict(STATE["models"]),
            "profiles": dict(STATE["profiles"]),
            "start": STATE["start"],
            "names": dict(STATE["names"]),
            "series": dict(STATE["series"]),
            "errors": dict(STATE["errors"]),
            "metrics": dict(STATE["metrics"]),
        }


def daily_history(days: int = 14) -> list[dict]:
    rows = db.query(
        "prediction",
        "SELECT substr(occurred_at, 1, 10) AS day, SUM(quantity) AS quantity FROM demand WHERE source IN (?, ?) GROUP BY substr(occurred_at, 1, 10) ORDER BY day DESC LIMIT ?",
        (*REAL_SOURCES, days),
    )
    return [
        {"date": row["day"], "quantity": round(float(row["quantity"]), 1)}
        for row in reversed(rows)
    ]


def build_forecast(horizon: int) -> dict:
    state = ensure_state()
    now = hour_floor(datetime.now(timezone.utc))
    hours = [
        (now + timedelta(hours=step)).strftime("%H:%M")
        for step in range(1, horizon + 1)
    ]
    history = daily_history()
    profiles = state["profiles"]

    if not profiles:
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "horizon_hours": horizon,
            "status": "waiting_for_real_data",
            "message": state["metrics"].get("message", ""),
            "hours": hours,
            "totals": [0.0] * horizon,
            "total_units": 0.0,
            "dishes": [],
            "model": state["metrics"],
            "history": history,
        }

    dishes = []
    totals = [0.0] * horizon
    for dish_id, profile in profiles.items():
        model = state["models"].get(dish_id)
        if model is not None:
            values = extend_to_now(state["series"][dish_id], state["start"], now)
            hourly = []
            for _ in range(horizon):
                row = features_at(values, state["start"], len(values))
                value = max(0.0, float(model.predict(np.array([row]))[0]))
                hourly.append(round(value, 1))
                values = np.append(values, value)
            method = "model"
        else:
            hourly = profile_forecast(profile, now, horizon)
            method = "profile"

        for index, value in enumerate(hourly):
            totals[index] += value
        error = state["errors"].get(dish_id)
        dishes.append(
            {
                "dish_id": dish_id,
                "dish_name": state["names"].get(dish_id, f"Dish {dish_id}"),
                "hourly": hourly,
                "total": round(sum(hourly), 1),
                "mae": round(float(error), 2) if error is not None else None,
                "method": method,
            }
        )

    dishes.sort(key=lambda item: item["total"], reverse=True)
    total_units = sum(totals)
    for dish in dishes:
        dish["share"] = round(100 * dish["total"] / total_units, 1) if total_units else 0.0

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "horizon_hours": horizon,
        "status": state["metrics"].get("status", "profile_only"),
        "message": state["metrics"].get("message", ""),
        "hours": hours,
        "totals": [round(total, 1) for total in totals],
        "total_units": round(total_units, 1),
        "dishes": dishes,
        "model": state["metrics"],
        "history": history,
    }


def cleanup() -> None:
    db.execute("prediction", "DELETE FROM demand WHERE source NOT IN (?, ?)", REAL_SOURCES)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.script("prediction", SCHEMA)
    cleanup()
    with LOCK:
        STATE["initialized"] = False
        STATE["dirty"] = True
    yield


app = FastAPI(title="Forecast service", lifespan=lifespan)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "prediction",
        "trained": bool(STATE["models"]),
        "profiles": len(STATE["profiles"]),
    }


@app.get("/model")
def model_info():
    state = ensure_state()
    return state["metrics"]


@app.get("/forecast")
def forecast(horizon: int = 6):
    return build_forecast(max(1, min(horizon, 12)))


@app.get("/history")
def history(days: int = 14):
    return daily_history(max(1, min(days, 60)))


@app.post("/observations", status_code=201)
def add_observations(payload: ObservationBatch):
    moment = payload.occurred_at or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    stamp = moment.isoformat(timespec="seconds")
    db.executemany(
        "prediction",
        "INSERT INTO demand (dish_id, dish_name, quantity, occurred_at, source) VALUES (?, ?, ?, ?, 'reel')",
        [
            (item.dish_id, item.dish_name, item.quantity, stamp)
            for item in payload.items
        ],
    )
    with LOCK:
        STATE["dirty"] = True
    return {"saved": len(payload.items), "occurred_at": stamp}
