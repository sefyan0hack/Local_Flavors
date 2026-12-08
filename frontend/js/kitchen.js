const COLUMNS = [
  { status: "en_attente", label: "Waiting", action: "en_preparation", actionLabel: "Start" },
  { status: "en_preparation", label: "Preparing", action: "prete", actionLabel: "Mark ready" },
  { status: "prete", label: "Ready", action: "servie", actionLabel: "Served" },
  { status: "servie", label: "Served", action: null, actionLabel: "" },
];

const board = document.getElementById("kitchen-board");
const metrics = document.getElementById("kitchen-metrics");
const refreshButton = document.getElementById("refresh");

let busy = false;

function renderMetrics(stats) {
  const counts = (stats && stats.counts) || {};
  const values = [counts.en_attente || 0, counts.en_preparation || 0, counts.prete || 0, counts.servie || 0];
  metrics.innerHTML = values
    .map((value, index) => `<div class="metric"><div class="value">${value}</div><div class="label">${COLUMNS[index].label}</div></div>`)
    .join("");
}

function renderTicket(ticket, column) {
  const items = ticket.items
    .map((item) => `<li><span>${esc(item.name)}</span><span>x${item.quantity}</span></li>`)
    .join("");
  const action = column.action
    ? `<button class="button small" data-ticket="${esc(ticket.id)}" data-status="${column.action}" type="button">${column.actionLabel}</button>`
    : `<span class="eta">Done</span>`;
  return `
    <article class="ticket">
      <div class="ticket-head"><strong>${esc(ticket.id)}</strong><time>${clock(ticket.created_at)}</time></div>
      <div class="customer">${esc(ticket.customer_name)}</div>
      <div class="restaurant">${esc(ticket.restaurant_name)}</div>
      <ul>${items}</ul>
      <div class="ticket-foot">
        <span class="eta">~${ticket.estimated_minutes} min</span>
        ${action}
      </div>
    </article>`;
}

function render(data) {
  renderMetrics(data.stats);
  const tickets = data.tickets || [];
  board.innerHTML = COLUMNS.map((column) => {
    const columnTickets = tickets.filter((ticket) => ticket.status === column.status);
    const content = columnTickets.length
      ? columnTickets.map((ticket) => renderTicket(ticket, column)).join("")
      : '<p class="empty">No tickets.</p>';
    return `
      <div class="column">
        <div class="column-head"><h3>${column.label}</h3><span>${columnTickets.length}</span></div>
        ${content}
      </div>`;
  }).join("");
}

async function load() {
  try {
    const data = await api("/kitchen");
    render(data);
  } catch (error) {
    board.innerHTML = `<p class="notice">Kitchen service unavailable: ${esc(error.message)}</p>`;
  }
}

async function advance(ticketId, status) {
  busy = true;
  try {
    await api(`/kitchen/tickets/${ticketId}/status`, { method: "PUT", body: JSON.stringify({ status }) });
    await load();
  } catch (error) {
    board.innerHTML = `<p class="notice">Update failed: ${esc(error.message)}</p>`;
  } finally {
    busy = false;
  }
}

board.addEventListener("click", (event) => {
  const button = event.target.closest("[data-ticket]");
  if (!button) return;
  advance(button.dataset.ticket, button.dataset.status);
});

refreshButton.addEventListener("click", load);

renderServiceStrip(document.getElementById("service-strip"));
load();
setInterval(() => {
  if (!busy) load();
}, 6000);
