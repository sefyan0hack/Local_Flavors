const metricsBox = document.getElementById("analytics-metrics");
const hourlyChart = document.getElementById("hourly-chart");
const historyChart = document.getElementById("history-chart");
const productionTable = document.querySelector("#production-table tbody");
const stockList = document.getElementById("stock-list");
const hourlyCaption = document.getElementById("hourly-caption");
const planCaption = document.getElementById("plan-caption");
const modelFoot = document.getElementById("model-foot");
const statusBanner = document.getElementById("status-banner");
const horizonSelect = document.getElementById("horizon");
const refreshButton = document.getElementById("refresh");
const exportButton = document.getElementById("export");
const autoRefresh = document.getElementById("auto-refresh");

let lastData = null;
let loading = false;
let timer = null;

function display(value, digits) {
  if (value === null || value === undefined) return "-";
  return number(value, digits);
}

function statusText(status) {
  const labels = {
    trained: "Model trained",
    profile_only: "Hourly profile",
    waiting_for_real_data: "Waiting for orders",
  };
  return labels[status] || status || "-";
}

function setBanner(kind, title, message) {
  statusBanner.className = `status-banner ${kind}`;
  statusBanner.innerHTML = `
    <span class="status-dot"></span>
    <div>
      <strong>${esc(title)}</strong>
      <p>${esc(message)}</p>
    </div>`;
}

function renderMetrics(data) {
  const model = data.model || {};
  const dishes = data.dishes || [];
  const tracked = dishes.length;
  const modeled = model.modeled_dishes || 0;
  const coverage = tracked ? Math.round((modeled / tracked) * 100) : 0;
  metricsBox.innerHTML = `
    <div class="metric"><div class="value">${number(data.total_units || 0, 0)}</div><div class="label">Forecast portions</div></div>
    <div class="metric"><div class="value">${tracked}</div><div class="label">Dishes tracked</div></div>
    <div class="metric"><div class="value">${coverage}%</div><div class="label">Model coverage</div></div>
    <div class="metric"><div class="value">${display(model.mae, 2)}</div><div class="label">Mean absolute error</div></div>`;
}

function renderModel(data) {
  const model = data.model || {};
  document.getElementById("model-status").textContent = statusText(data.status);
  document.getElementById("model-algorithm").textContent = model.algorithm || "-";
  document.getElementById("model-samples").textContent = number(model.samples || 0);
  document.getElementById("model-r2").textContent = display(model.r2, 2);
  document.getElementById("model-dishes").textContent = number(model.modeled_dishes || 0);
  document.getElementById("model-profiles").textContent = number(model.profile_dishes || 0);
  const features = model.features || [];
  document.getElementById("model-features").innerHTML = features
    .map((feature) => `<span class="feature-chip">${esc(feature)}</span>`)
    .join("");
  document.getElementById("model-updated").textContent = data.generated_at
    ? `Updated ${stamp(data.generated_at)} - ${model.message || "Forecast ready."}`
    : "Waiting for the first forecast.";
}

function barChart(container, labels, values) {
  if (!values.length) {
    container.innerHTML = '<p class="empty">No forecast available.</p>';
    return;
  }
  const width = 640;
  const height = 240;
  const top = 26;
  const bottom = 34;
  const left = 38;
  const right = 12;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const max = Math.max(1, ...values);
  const step = plotWidth / values.length;
  const barWidth = Math.min(52, step * 0.56);
  const grid = [0, 0.25, 0.5, 0.75, 1]
    .map((ratio) => {
      const y = top + plotHeight - plotHeight * ratio;
      return `<line class="grid-line" x1="${left}" y1="${y}" x2="${width - right}" y2="${y}"></line><text x="${left - 8}" y="${y + 4}" text-anchor="end">${Math.round(max * ratio)}</text>`;
    })
    .join("");
  const bars = values
    .map((value, index) => {
      const barHeight = Math.max(2, (value / max) * plotHeight);
      const x = left + step * index + (step - barWidth) / 2;
      const y = top + plotHeight - barHeight;
      return `<rect x="${x}" y="${y}" width="${barWidth}" height="${barHeight}" rx="6" fill="#b4451b" opacity="0.85"></rect>
        <text class="chart-value" x="${x + barWidth / 2}" y="${y - 8}" text-anchor="middle">${number(value, 0)}</text>
        <text x="${x + barWidth / 2}" y="${height - 12}" text-anchor="middle">${esc(labels[index])}</text>`;
    })
    .join("");
  container.innerHTML = `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Hourly demand forecast">${grid}${bars}</svg>`;
}

function lineChart(container, labels, values) {
  if (!values.length) {
    container.innerHTML = '<p class="empty">No history available.</p>';
    return;
  }
  if (values.length === 1) {
    container.innerHTML = `
      <div class="chart-single">
        <div class="chart-single-value">${number(values[0], 0)}</div>
        <p class="empty">Portions ordered on ${esc(labels[0])}.</p>
      </div>`;
    return;
  }
  const width = 640;
  const height = 240;
  const top = 24;
  const bottom = 34;
  const left = 40;
  const right = 14;
  const plotWidth = width - left - right;
  const plotHeight = height - top - bottom;
  const max = Math.max(1, ...values);
  const step = plotWidth / (values.length - 1);
  const points = values.map((value, index) => [left + step * index, top + plotHeight - (value / max) * plotHeight]);
  const path = points.map((point) => `${point[0].toFixed(1)},${point[1].toFixed(1)}`).join(" ");
  const area = `M ${left},${top + plotHeight} L ${path.replace(/ /g, " L ")} L ${left + plotWidth},${top + plotHeight} Z`;
  const grid = [0, 0.5, 1]
    .map((ratio) => {
      const y = top + plotHeight - plotHeight * ratio;
      return `<line class="grid-line" x1="${left}" y1="${y}" x2="${width - right}" y2="${y}"></line><text x="${left - 8}" y="${y + 4}" text-anchor="end">${Math.round(max * ratio)}</text>`;
    })
    .join("");
  const dots = points
    .map((point) => `<circle cx="${point[0].toFixed(1)}" cy="${point[1].toFixed(1)}" r="3" fill="#b4451b"></circle>`)
    .join("");
  const ticks = labels
    .map((label, index) => `<text x="${points[index][0].toFixed(1)}" y="${height - 12}" text-anchor="middle">${esc(label)}</text>`)
    .join("");
  container.innerHTML = `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Order history">${grid}
    <path d="${area}" fill="#b4451b" opacity="0.1"></path>
    <polyline points="${path}" fill="none" stroke="#b4451b" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"></polyline>
    ${dots}${ticks}</svg>`;
}

function renderProduction(data) {
  const dishes = data.dishes || [];
  if (!dishes.length) {
    productionTable.innerHTML = '<tr><td colspan="5" class="empty">No confirmed orders yet.</td></tr>';
    planCaption.textContent = "Estimated quantities for the selected horizon.";
    return;
  }
  productionTable.innerHTML = dishes
    .map(
      (dish) => `
      <tr>
        <td>${esc(dish.dish_name)}<div class="bar"><span style="width:${Math.min(100, dish.share)}%"></span></div></td>
        <td class="num">${number(dish.total, 0)}</td>
        <td class="num">${number(dish.share, 1)} %</td>
        <td><span class="method-tag ${dish.method === "model" ? "model" : "profile"}">${dish.method === "model" ? "Model" : "Profile"}</span></td>
        <td class="num">${display(dish.mae, 2)}</td>
      </tr>`
    )
    .join("");
  planCaption.textContent = `Estimated quantities for ${data.hours.join(", ")}.`;
}

function renderStock(stock) {
  const rows = [...stock].sort((a, b) => a.available - b.available).slice(0, 8);
  if (!rows.length) {
    stockList.innerHTML = '<p class="empty">No stock data available.</p>';
    return;
  }
  stockList.innerHTML = rows
    .map(
      (row) => `
      <div class="stock-row ${row.available <= 20 ? "low" : ""}">
        <span>${esc(row.ingredient)}</span>
        <span class="qty">${number(row.available, 0)} / ${number(row.quantity, 0)} portions</span>
      </div>`
    )
    .join("");
}

function exportCsv() {
  if (!lastData || !(lastData.dishes || []).length) {
    setBanner("warn", "Nothing to export", "Place a confirmed order first so the forecast has real data.");
    return;
  }
  const lines = [["Dish", "Forecast portions", "Share percent", "Method", "MAE"]];
  lastData.dishes.forEach((dish) => {
    lines.push([dish.dish_name, dish.total, dish.share, dish.method === "model" ? "Model" : "Profile", dish.mae ?? ""]);
  });
  const csv = lines.map((line) => line.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `production-plan-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

function waitState(message) {
  hourlyChart.innerHTML = `<p class="notice">${esc(message)}</p>`;
  historyChart.innerHTML = '<p class="notice">No real order history yet.</p>';
  hourlyCaption.textContent = "Waiting for confirmed orders.";
  planCaption.textContent = "Waiting for confirmed orders.";
  productionTable.innerHTML = '<tr><td colspan="5" class="empty">No confirmed orders yet.</td></tr>';
  document.getElementById("model-updated").textContent = "Waiting for the first forecast.";
  document.getElementById("model-features").innerHTML = "";
}

async function load() {
  if (loading) return;
  loading = true;
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
  const horizon = Number(horizonSelect.value) || 6;
  refreshButton.disabled = true;
  refreshButton.textContent = "Refreshing...";
  try {
    const [data, stock] = await Promise.all([api(`/analytics?horizon=${horizon}`), api("/stock")]);
    lastData = data;
    renderMetrics(data);
    renderModel(data);
    renderStock(stock);
    const history = data.history || [];
    const waiting = data.status === "waiting_for_real_data" || !(data.dishes || []).length;
    if (waiting) {
      waitState(data.message || "No real order recorded yet. Forecasts appear after the first confirmed orders.");
      setBanner("warn", "Waiting for real orders", data.message || "No real order recorded yet.");
      return;
    }
    setBanner(
      data.status === "trained" ? "ok" : "info",
      data.status === "trained" ? "Model trained on real orders" : "Hourly profile forecast",
      data.message || "Forecast generated from confirmed orders."
    );
    barChart(hourlyChart, data.hours, data.totals);
    hourlyCaption.textContent = `Next hours: ${data.hours.join(", ")}. Estimated total: ${number(data.total_units, 0)} portions.`;
    if (history.length) {
      lineChart(
        historyChart,
        history.map((item) => item.date.slice(5).replace("-", "/")),
        history.map((item) => item.quantity)
      );
    } else {
      historyChart.innerHTML = '<p class="notice">No real order history yet.</p>';
    }
    renderProduction(data);
    modelFoot.textContent = `${data.model.algorithm} - ${number(data.model.samples)} training rows - ${number(data.model.modeled_dishes || 0)} modeled dish(es), ${number(data.model.profile_dishes || 0)} profile dish(es).`;
  } catch (error) {
    setBanner("fail", "Forecast unavailable", error.message);
    hourlyChart.innerHTML = `<p class="notice">Forecast unavailable: ${esc(error.message)}</p>`;
    historyChart.innerHTML = "";
  } finally {
    refreshButton.disabled = false;
    refreshButton.textContent = "Refresh";
    loading = false;
  }
}

function schedule() {
  if (timer) clearTimeout(timer);
  if (!autoRefresh.checked) return;
  timer = setTimeout(async () => {
    await load();
    schedule();
  }, 20000);
}

refreshButton.addEventListener("click", async () => {
  await load();
  schedule();
});

exportButton.addEventListener("click", exportCsv);

horizonSelect.addEventListener("change", async () => {
  await load();
  schedule();
});

autoRefresh.addEventListener("change", schedule);

renderServiceStrip(document.getElementById("service-strip"));
load();
schedule();
