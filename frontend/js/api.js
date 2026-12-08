const API_ROOT = "/api";

const SERVICE_LABELS = {
  gateway: "Gateway",
  catalog: "Catalog",
  orders: "Orders",
  inventory: "Inventory",
  payments: "Payments",
  kitchen: "Kitchen",
  prediction: "Forecast",
};

async function api(path, options = {}) {
  const response = await fetch(API_ROOT + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || "The server rejected the request");
  }
  return payload;
}

function esc(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function money(value) {
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(value) + " MAD";
}

function number(value, digits = 0) {
  return new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
}

function clock(iso) {
  return new Date(iso).toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" });
}

function stamp(iso) {
  if (!iso) return "-";
  return new Date(iso).toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

async function renderServiceStrip(element) {
  if (!element) return;
  try {
    const data = await api("/health");
    element.innerHTML = data.services
      .map((item) => {
        const label = SERVICE_LABELS[item.service] || item.service;
        const online = item.status === "ok";
        const cls = online ? "is-up" : "is-down";
        const state = online ? "online" : "offline";
        return `<span class="service-pill ${cls}" title="${esc(label)}: ${state}">${esc(label)}</span>`;
      })
      .join("");
  } catch (error) {
    element.innerHTML = "";
  }
}
