/* Watchdog dashboard: polls the API, renders site cards and event log. */

const $ = (sel) => document.querySelector(sel);

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json();
}

function timeAgo(ts) {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

function drawSpark(canvas, checks) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const pts = checks.slice().reverse().slice(0, 60);
  if (!pts.length) return;
  const maxMs = Math.max(100, ...pts.map((c) => c.response_ms || 0));
  const bw = w / Math.max(pts.length, 1);
  pts.forEach((c, i) => {
    const barH = Math.max(2, ((c.response_ms || 0) / maxMs) * (h - 6));
    ctx.fillStyle = c.ok ? "#3fb950" : "#f85149";
    ctx.fillRect(i * bw + 1, h - barH, Math.max(1, bw - 2), barH);
  });
}

function pct(v) {
  return v === null || v === undefined ? "n/a" : `${v}%`;
}

async function renderCards() {
  const sites = await api("/api/sites");
  const wrap = $("#cards");
  wrap.innerHTML = "";
  if (!sites.length) {
    wrap.innerHTML = '<p class="empty">No sites yet. Add your first URL above.</p>';
    return;
  }
  const tpl = $("#card-tpl");
  const histories = await Promise.all(
    sites.map((s) => api(`/api/sites/${s.id}/history?limit=60`))
  );
  sites.forEach((s, i) => {
    const el = tpl.content.cloneNode(true);
    const card = el.querySelector(".card");
    const dot = el.querySelector(".status");
    const latest = s.latest;
    let state = "paused";
    if (s.enabled) state = latest ? (latest.ok ? "up" : "down") : "paused";
    dot.classList.add(state);

    el.querySelector(".name").textContent = s.name;
    const a = el.querySelector(".url");
    a.textContent = s.url;
    a.href = s.url;

    drawSpark(el.querySelector(".spark"), histories[i]);

    el.querySelector(".stats").innerHTML =
      `<span>24h <b>${pct(s.uptime_24h.pct)}</b></span>` +
      `<span>7d <b>${pct(s.uptime_7d.pct)}</b></span>` +
      `<span>30d <b>${pct(s.uptime_30d.pct)}</b></span>` +
      `<span>avg <b>${s.uptime_24h.avg_ms !== null ? s.uptime_24h.avg_ms + " ms" : "n/a"}</b></span>`;

    el.querySelector(".last").textContent = latest
      ? `Last check ${timeAgo(latest.ts)}: HTTP ${latest.status_code ?? "-"}, ${latest.response_ms ?? "-"} ms${latest.error && !latest.ok ? " (" + latest.error + ")" : ""}`
      : "No checks yet.";

    const pauseBtn = el.querySelector(".pause");
    pauseBtn.textContent = s.enabled ? "⏸" : "▶";
    pauseBtn.onclick = async () => {
      await api(`/api/sites/${s.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: s.enabled ? 0 : 1 }),
      });
      refresh();
    };
    el.querySelector(".del").onclick = async () => {
      if (confirm(`Stop monitoring "${s.name}" and delete its history?`)) {
        await api(`/api/sites/${s.id}`, { method: "DELETE" });
        refresh();
      }
    };
    wrap.appendChild(card);
  });
  return sites;
}

async function renderEvents() {
  const events = await api("/api/events?limit=30");
  const ul = $("#event-list");
  ul.innerHTML = events.length
    ? events
        .map(
          (e) =>
            `<li class="${e.event_type}"><b>${e.event_type}</b> ${e.site_name} ` +
            `<span class="t">${new Date(e.ts * 1000).toLocaleString()} ${e.detail ? "· " + e.detail : ""}</span></li>`
        )
        .join("")
    : "<li>No events yet.</li>";
}

async function renderStatus() {
  const st = await api("/api/status");
  $("#summary").textContent =
    `${st.enabled} monitored · ${st.down} down` +
    (st.telegram ? " · Telegram on" : "") +
    (st.email ? " · Email on" : "");
  const dot = $("#health-dot");
  dot.className = "dot " + (st.down > 0 ? "down" : "up");
}

async function refresh() {
  try {
    await renderStatus();
    await renderCards();
    await renderEvents();
  } catch (e) {
    $("#summary").textContent = "connection error: " + e.message;
  }
}

$("#add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const name = $("#f-name").value.trim();
  const url = $("#f-url").value.trim();
  const interval = parseInt($("#f-interval").value, 10) || 60;
  try {
    await api("/api/sites", {
      method: "POST",
      body: JSON.stringify({ name, url, interval_sec: interval }),
    });
    $("#f-name").value = "";
    $("#f-url").value = "";
    refresh();
  } catch (err) {
    alert(err.message);
  }
});

refresh();
setInterval(refresh, 15000);
