const DELIVERY_FEE = 15;

const state = {
  restaurants: [],
  activeRestaurant: null,
  dishes: new Map(),
  cart: new Map(),
};

const elements = {
  tabs: document.getElementById("restaurant-tabs"),
  meta: document.getElementById("restaurant-meta"),
  grid: document.getElementById("dish-grid"),
  cartLines: document.getElementById("cart-lines"),
  subtotal: document.getElementById("subtotal"),
  delivery: document.getElementById("delivery"),
  total: document.getElementById("total"),
  submit: document.getElementById("submit-order"),
  name: document.getElementById("customer-name"),
  result: document.getElementById("order-result"),
  stats: document.getElementById("hero-stats"),
  strip: document.getElementById("service-strip"),
};

function cartCount() {
  return [...state.cart.values()].reduce((sum, quantity) => sum + quantity, 0);
}

function cartSubtotal() {
  let total = 0;
  state.cart.forEach((quantity, dishId) => {
    const dish = state.dishes.get(dishId);
    if (dish) total += dish.price * quantity;
  });
  return total;
}

function updateTotals() {
  const subtotal = cartSubtotal();
  const delivery = cartCount() ? DELIVERY_FEE : 0;
  elements.subtotal.textContent = money(subtotal);
  elements.delivery.textContent = money(delivery);
  elements.total.textContent = money(subtotal + delivery);
  elements.submit.disabled = state.cart.size === 0;
}

function renderTabs() {
  elements.tabs.innerHTML = state.restaurants
    .map(
      (restaurant) =>
        `<button class="tab ${restaurant.id === state.activeRestaurant ? "active" : ""}" data-restaurant="${restaurant.id}" type="button">${esc(restaurant.name)}</button>`
    )
    .join("");
}

function renderMenu() {
  const restaurant = state.restaurants.find((item) => item.id === state.activeRestaurant);
  if (!restaurant) return;
  elements.meta.textContent = `${restaurant.cuisine} - ${restaurant.city} - rated ${number(restaurant.rating, 1)}/5 - estimated delivery ${restaurant.delivery_minutes} min`;
  const dishes = restaurant.dishes || [];
  elements.grid.innerHTML = dishes
    .map((dish) => {
      const stockLabel = dish.available ? `${dish.available_units} portions available` : "Out of stock";
      const disabled = dish.available ? "" : "disabled";
      const label = dish.available ? "Add" : "Sold out";
      return `
        <article class="dish-card">
          <div class="dish-tags"><span>${esc(dish.category)}</span><span>${dish.prep_minutes} min</span></div>
          <h3>${esc(dish.name)}</h3>
          <p class="dish-desc">${esc(dish.description)}</p>
          <p class="dish-tags"><span>${esc(stockLabel)}</span></p>
          <div class="dish-foot">
            <span class="price">${number(dish.price, 2)}<small>MAD</small></span>
            <button class="button small" data-dish="${dish.id}" type="button" ${disabled}>${label}</button>
          </div>
        </article>`;
    })
    .join("");
}

function renderCart() {
  if (!state.cart.size) {
    elements.cartLines.innerHTML = '<p class="empty">Select a dish to get started.</p>';
    updateTotals();
    return;
  }
  elements.cartLines.innerHTML = [...state.cart.entries()]
    .map(([dishId, quantity]) => {
      const dish = state.dishes.get(dishId);
      if (!dish) return "";
      return `
        <div class="cart-line">
          <div>
            <div class="name">${esc(dish.name)}</div>
            <div class="unit">${money(dish.price)} each</div>
          </div>
          <div class="stepper">
            <button type="button" data-action="minus" data-dish="${dishId}">-</button>
            <span>${quantity}</span>
            <button type="button" data-action="plus" data-dish="${dishId}">+</button>
          </div>
          <div class="line-total">${money(dish.price * quantity)}</div>
        </div>`;
    })
    .join("");
  updateTotals();
}

function addToCart(dishId) {
  const dish = state.dishes.get(dishId);
  if (!dish) return;
  const current = state.cart.get(dishId) || 0;
  if (current >= dish.available_units) return;
  state.cart.set(dishId, current + 1);
  renderCart();
}

function removeFromCart(dishId) {
  const current = state.cart.get(dishId) || 0;
  if (current <= 1) {
    state.cart.delete(dishId);
  } else {
    state.cart.set(dishId, current - 1);
  }
  renderCart();
}

function statusClass(status) {
  if (status === "termine") return "done";
  if (status === "echec" || status === "refuse") return "fail";
  return "warn";
}

function badgeClass(status) {
  if (status === "confirmee") return "ok";
  if (status === "refusee") return "warn";
  return "fail";
}

function statusLabel(status) {
  const labels = { confirmee: "Order confirmed", refusee: "Order declined", echouee: "Order failed", livree: "Order delivered" };
  return labels[status] || status;
}

function renderResult(order) {
  elements.result.hidden = false;
  elements.result.innerHTML = `
    <div class="result-head">
      <span class="badge ${badgeClass(order.status)}">${esc(statusLabel(order.status))}</span>
      <code>${esc(order.id)}</code>
    </div>
    <ol class="timeline">
      ${order.steps
        .map(
          (step) => `
        <li class="${statusClass(step.status)}">
          <span class="dot"></span>
          <div>
            <strong>${esc(step.name)}</strong>
            <p>${esc(step.detail)}</p>
          </div>
        </li>`
        )
        .join("")}
    </ol>
    <p class="empty">Total billed: ${money(order.total)}</p>`;
}

function renderError(message) {
  elements.result.hidden = false;
  elements.result.innerHTML = `
    <div class="result-head"><span class="badge fail">Order unavailable</span></div>
    <p class="empty">${esc(message)}</p>`;
}

async function submitOrder() {
  const customerName = elements.name.value.trim();
  if (customerName.length < 2) {
    renderError("Please enter the customer name before submitting.");
    elements.name.focus();
    return;
  }
  if (!state.cart.size) return;

  const payload = {
    customer_name: customerName,
    restaurant_id: state.activeRestaurant,
    payment_method: "card",
    items: [...state.cart.entries()].map(([dishId, quantity]) => ({ dish_id: Number(dishId), quantity })),
  };

  elements.submit.disabled = true;
  elements.submit.textContent = "Processing...";
  try {
    const order = await api("/orders", { method: "POST", body: JSON.stringify(payload) });
    renderResult(order);
    if (order.status === "confirmee") {
      state.cart.clear();
      renderCart();
      loadMenu();
    }
  } catch (error) {
    renderError(error.message);
  } finally {
    elements.submit.textContent = "Place order";
    updateTotals();
    loadOverview();
  }
}

function renderStats(overview, dishCount) {
  const orders = overview.orders || {};
  const kitchen = overview.kitchen || {};
  elements.stats.innerHTML = `
    <div class="stat-card"><div class="stat-value">${number(dishCount)}</div><div class="stat-label">Dishes on menu</div></div>
    <div class="stat-card"><div class="stat-value">${number(orders.total_orders || 0)}</div><div class="stat-label">Orders recorded</div></div>
    <div class="stat-card"><div class="stat-value">${number(kitchen.open_tickets || 0)}</div><div class="stat-label">Kitchen tickets</div></div>
    <div class="stat-card"><div class="stat-value">${money(orders.revenue || 0)}</div><div class="stat-label">Revenue</div></div>`;
}

async function loadOverview() {
  try {
    const [overview, stats] = await Promise.all([api("/overview"), api("/menu")]);
    const dishCount = stats.restaurants.reduce((sum, restaurant) => sum + restaurant.dishes.length, 0);
    renderStats(overview, dishCount);
  } catch (error) {
    elements.stats.innerHTML = `<div class="stat-card"><div class="stat-value">-</div><div class="stat-label">Statistics unavailable</div></div>`;
  }
}

async function loadMenu() {
  try {
    const data = await api("/menu");
    state.restaurants = data.restaurants;
    state.dishes = new Map();
    data.restaurants.forEach((restaurant) => {
      restaurant.dishes.forEach((dish) => state.dishes.set(dish.id, dish));
    });
    if (!state.activeRestaurant || !state.restaurants.some((item) => item.id === state.activeRestaurant)) {
      state.activeRestaurant = state.restaurants[0] ? state.restaurants[0].id : null;
    }
    [...state.cart.keys()].forEach((dishId) => {
      const dish = state.dishes.get(dishId);
      if (!dish || !dish.available) state.cart.delete(dishId);
    });
    state.cart.forEach((quantity, dishId) => {
      const dish = state.dishes.get(dishId);
      if (!dish) state.cart.delete(dishId);
      else if (quantity > dish.available_units) state.cart.set(dishId, Math.max(1, dish.available_units));
    });
    renderTabs();
    renderMenu();
    renderCart();
  } catch (error) {
    elements.grid.innerHTML = `<p class="notice">Catalog unavailable: ${esc(error.message)}</p>`;
  }
}

elements.tabs.addEventListener("click", (event) => {
  const button = event.target.closest("[data-restaurant]");
  if (!button) return;
  const restaurantId = Number(button.dataset.restaurant);
  if (restaurantId === state.activeRestaurant) return;
  state.cart.clear();
  state.activeRestaurant = restaurantId;
  renderTabs();
  renderMenu();
  renderCart();
});

elements.grid.addEventListener("click", (event) => {
  const button = event.target.closest("[data-dish]");
  if (!button) return;
  addToCart(Number(button.dataset.dish));
});

elements.cartLines.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const dishId = Number(button.dataset.dish);
  if (button.dataset.action === "plus") addToCart(dishId);
  else removeFromCart(dishId);
});

elements.submit.addEventListener("click", submitOrder);

renderServiceStrip(elements.strip);
loadMenu();
loadOverview();
