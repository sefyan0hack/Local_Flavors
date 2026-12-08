import json
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from shared import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS restaurants (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    city TEXT NOT NULL,
    rating DOUBLE PRECISION NOT NULL,
    delivery_minutes INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS dishes (
    id INTEGER PRIMARY KEY,
    restaurant_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    price DOUBLE PRECISION NOT NULL,
    category TEXT NOT NULL,
    prep_minutes INTEGER NOT NULL,
    recipe TEXT NOT NULL
);
"""

RESTAURANTS = [
    {"id": 1, "name": "The Harbour Counter", "cuisine": "Seafood", "city": "Casablanca", "rating": 4.7, "delivery_minutes": 28},
    {"id": 2, "name": "The Green Table", "cuisine": "Healthy", "city": "Rabat", "rating": 4.5, "delivery_minutes": 22},
    {"id": 3, "name": "Atlas Pizzeria", "cuisine": "Italian", "city": "Marrakech", "rating": 4.6, "delivery_minutes": 25},
]

DISHES = [
    {"id": 1, "restaurant_id": 1, "name": "Ocean Burger", "description": "Brioche bun, grilled fish fillet, tomato and crisp lettuce.", "price": 85.0, "category": "Main", "prep_minutes": 15, "recipe": [{"ingredient": "burger bun", "quantity": 1}, {"ingredient": "fish fillet", "quantity": 1}, {"ingredient": "tomato", "quantity": 1}, {"ingredient": "lettuce", "quantity": 1}]},
    {"id": 2, "restaurant_id": 1, "name": "Shrimp Tacos", "description": "Corn tortilla, sauteed shrimp and house sauce.", "price": 70.0, "category": "Main", "prep_minutes": 12, "recipe": [{"ingredient": "corn tortilla", "quantity": 1}, {"ingredient": "shrimp", "quantity": 1}, {"ingredient": "sauce", "quantity": 1}, {"ingredient": "cheese", "quantity": 1}, {"ingredient": "lettuce", "quantity": 1}]},
    {"id": 3, "restaurant_id": 1, "name": "Ocean Salad", "description": "Shrimp, avocado, cherry tomato and lime.", "price": 55.0, "category": "Starter", "prep_minutes": 8, "recipe": [{"ingredient": "lettuce", "quantity": 1}, {"ingredient": "shrimp", "quantity": 1}, {"ingredient": "tomato", "quantity": 1}, {"ingredient": "avocado", "quantity": 1}]},
    {"id": 4, "restaurant_id": 1, "name": "Fish Soup", "description": "Saffron broth and homemade croutons.", "price": 45.0, "category": "Starter", "prep_minutes": 10, "recipe": [{"ingredient": "fish", "quantity": 1}, {"ingredient": "cream", "quantity": 1}, {"ingredient": "bread", "quantity": 1}]},
    {"id": 5, "restaurant_id": 2, "name": "Quinoa Bowl", "description": "Quinoa, chickpeas, avocado and fresh tomato.", "price": 60.0, "category": "Main", "prep_minutes": 9, "recipe": [{"ingredient": "quinoa", "quantity": 1}, {"ingredient": "avocado", "quantity": 1}, {"ingredient": "tomato", "quantity": 1}, {"ingredient": "chickpeas", "quantity": 1}]},
    {"id": 6, "restaurant_id": 2, "name": "Chicken Wrap", "description": "Whole wheat tortilla, grilled chicken, lettuce and yogurt sauce.", "price": 65.0, "category": "Main", "prep_minutes": 11, "recipe": [{"ingredient": "wheat tortilla", "quantity": 1}, {"ingredient": "chicken", "quantity": 1}, {"ingredient": "lettuce", "quantity": 1}, {"ingredient": "sauce", "quantity": 1}]},
    {"id": 7, "restaurant_id": 2, "name": "Caesar Salad", "description": "Grilled chicken, parmesan and golden croutons.", "price": 58.0, "category": "Starter", "prep_minutes": 8, "recipe": [{"ingredient": "lettuce", "quantity": 1}, {"ingredient": "chicken", "quantity": 1}, {"ingredient": "parmesan", "quantity": 1}, {"ingredient": "bread", "quantity": 1}]},
    {"id": 8, "restaurant_id": 2, "name": "Fresh Orange Juice", "description": "Oranges pressed daily, no added sugar.", "price": 25.0, "category": "Drink", "prep_minutes": 4, "recipe": [{"ingredient": "orange", "quantity": 3}]},
    {"id": 9, "restaurant_id": 3, "name": "Margherita Pizza", "description": "Tomato sauce, mozzarella and fresh basil.", "price": 65.0, "category": "Main", "prep_minutes": 14, "recipe": [{"ingredient": "dough", "quantity": 1}, {"ingredient": "tomato", "quantity": 1}, {"ingredient": "cheese", "quantity": 1}]},
    {"id": 10, "restaurant_id": 3, "name": "Chicken Pizza", "description": "Marinated chicken, mushrooms and mozzarella.", "price": 80.0, "category": "Main", "prep_minutes": 16, "recipe": [{"ingredient": "dough", "quantity": 1}, {"ingredient": "chicken", "quantity": 1}, {"ingredient": "cheese", "quantity": 1}, {"ingredient": "mushroom", "quantity": 1}]},
    {"id": 11, "restaurant_id": 3, "name": "Pasta Bolognese", "description": "Slow-cooked beef sauce and parmesan.", "price": 75.0, "category": "Main", "prep_minutes": 13, "recipe": [{"ingredient": "pasta", "quantity": 1}, {"ingredient": "beef", "quantity": 1}, {"ingredient": "tomato", "quantity": 1}]},
    {"id": 12, "restaurant_id": 3, "name": "Tiramisu", "description": "Mascarpone, coffee and soaked biscuit.", "price": 35.0, "category": "Dessert", "prep_minutes": 5, "recipe": [{"ingredient": "mascarpone", "quantity": 1}, {"ingredient": "coffee", "quantity": 1}, {"ingredient": "biscuit", "quantity": 1}]},
]


def seed() -> None:
    db.script("catalog", SCHEMA)
    db.executemany(
        "catalog",
        "INSERT OR REPLACE INTO restaurants (id, name, cuisine, city, rating, delivery_minutes) VALUES (?, ?, ?, ?, ?, ?)",
        [(item["id"], item["name"], item["cuisine"], item["city"], item["rating"], item["delivery_minutes"]) for item in RESTAURANTS],
    )
    db.executemany(
        "catalog",
        "INSERT OR REPLACE INTO dishes (id, restaurant_id, name, description, price, category, prep_minutes, recipe) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(item["id"], item["restaurant_id"], item["name"], item["description"], item["price"], item["category"], item["prep_minutes"], json.dumps(item["recipe"])) for item in DISHES],
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed()
    yield


app = FastAPI(title="Catalog service", lifespan=lifespan)

DISH_QUERY = "SELECT d.*, r.name AS restaurant_name FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id"


def serialize(row: dict) -> dict:
    return {**row, "recipe": json.loads(row["recipe"])}


@app.get("/health")
def health():
    return {"status": "ok", "service": "catalog"}


@app.get("/restaurants")
def list_restaurants():
    return db.query("catalog", "SELECT * FROM restaurants ORDER BY id")


@app.get("/dishes")
def list_dishes(restaurant_id: int | None = None, ids: str | None = None):
    clauses = []
    params: list = []
    if restaurant_id is not None:
        clauses.append("d.restaurant_id = ?")
        params.append(restaurant_id)
    if ids:
        wanted = [int(part) for part in ids.split(",") if part.strip().isdigit()]
        if not wanted:
            return []
        clauses.append("d.id IN (" + ", ".join("?" for _ in wanted) + ")")
        params.extend(wanted)
    sql = DISH_QUERY + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY d.id"
    return [serialize(row) for row in db.query("catalog", sql, tuple(params))]


@app.get("/dishes/{dish_id}")
def get_dish(dish_id: int):
    rows = db.query("catalog", DISH_QUERY + " WHERE d.id = ?", (dish_id,))
    if not rows:
        raise HTTPException(status_code=404, detail="Dish not found")
    return serialize(rows[0])
