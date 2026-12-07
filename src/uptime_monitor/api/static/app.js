"use strict";

const $ = (selector) => document.querySelector(selector);

const state = {
  token: sessionStorage.getItem("token"),
  user: null,
  names: new Map(),
  subscribed: new Set(),
};
const views = { services: { cursor: null }, incidents: { cursor: null } };
let activeTab = "dashboard";
let timer = null;
let toastTimer = null;
let checksTarget = null;

/* ---------- helpers: DOM is built with text nodes only, never from HTML strings ---------- */

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  node.append(...children.flat().filter((child) => child != null && child !== false));
  return node;
}

const badge = (text, kind) => el("span", { class: `badge ${kind}` }, text);
const fmtTime = (iso) => (iso ? new Date(iso).toLocaleString("uk-UA") : "-");
const fmtNum = (value) => (value == null ? "-" : String(value));

function fmtDuration(seconds) {
  if (seconds == null) return "триває";
  const total = Math.round(seconds);
  if (total < 60) return `${total} с`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes} хв ${total % 60} с`;
  return `${Math.floor(minutes / 60)} год ${minutes % 60} хв`;
}

function uptimeBadge(percent) {
  if (percent == null) return badge("немає даних", "muted");
  const kind = percent >= 99 ? "good" : percent >= 95 ? "warn" : "bad";
  return badge(`${percent}%`, kind);
}

/* ---------- API client ---------- */

class ApiError extends Error {
  constructor(status, problem) {
    super(problem?.detail ?? `HTTP ${status}`);
    this.status = status;
    this.problem = problem;
  }
}

async function api(path, { method = "GET", body, params } = {}) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
  }
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (state.token) headers.Authorization = `Bearer ${state.token}`;

  const response = await fetch(url, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  $("#cid").textContent = response.headers.get("X-Correlation-ID") ?? "-";

  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && state.token) logout();
    throw new ApiError(response.status, data);
  }
  return data;
}

function toast(message, kind = "ok", detail = "") {
  const box = $("#toast");
  box.className = kind;
  box.replaceChildren(el("strong", {}, message), detail ? el("div", { class: "small" }, detail) : null);
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 7000);
}

function reportError(error) {
  if (error instanceof ApiError) {
    const problem = error.problem ?? {};
    toast(`${error.status} ${problem.title ?? "Помилка"}: ${error.message}`, "error", problem.type ?? "");
  } else {
    toast("Не вдалося зв'язатися із сервером", "error", String(error));
  }
}

const guard = (handler) => async (...args) => {
  try {
    await handler(...args);
  } catch (error) {
    reportError(error);
  }
};

/* ---------- session ---------- */

async function login(email, password) {
  const data = await api("/auth/login", { method: "POST", body: { email, password } });
  state.token = data.access_token;
  sessionStorage.setItem("token", state.token);
  await enterApp();
}

async function enterApp() {
  state.user = await api("/auth/me");
  const isOwner = state.user.role === "owner";
  $("#whoami").textContent = `${state.user.email} (${state.user.role})`;
  $("#users-tab").hidden = !isOwner;
  $("#service-form").hidden = !isOwner;
  $("#auth").hidden = true;
  $("#app").hidden = false;
  $("#session").hidden = false;
  await loadSubscriptions();
  await showTab("dashboard");
  startTimer();
}

function logout() {
  state.token = null;
  state.user = null;
  sessionStorage.removeItem("token");
  stopTimer();
  $("#app").hidden = true;
  $("#session").hidden = true;
  $("#auth").hidden = false;
}

/* ---------- tabs and auto refresh ---------- */

const refreshers = {
  dashboard: () => loadDashboard(),
  services: () => loadServices(true),
  incidents: () => loadIncidents(true),
  users: () => loadUsers(),
};

function showTab(name) {
  activeTab = name;
  for (const button of document.querySelectorAll("#tabs button")) {
    button.classList.toggle("active", button.dataset.tab === name);
  }
  for (const tab of document.querySelectorAll(".tab")) {
    tab.hidden = tab.id !== `tab-${name}`;
  }
  return refreshers[name]();
}

function startTimer() {
  stopTimer();
  timer = setInterval(() => {
    const live = ["dashboard", "incidents"].includes(activeTab);
    if ($("#auto").checked && live && !document.hidden) {
      refreshers[activeTab]().catch(reportError);
    }
  }, 5000);
}

function stopTimer() {
  clearInterval(timer);
  timer = null;
}

/* ---------- dashboard ---------- */

async function loadDashboard() {
  const rows = await api("/reports/availability", {
    params: { hours: $("#period").value, limit: 100 },
  });
  rows.forEach((row) => state.names.set(row.service_id, row.name));
  $("#dashboard-body").replaceChildren(
    ...rows.map((row) =>
      el(
        "tr",
        { class: row.open_incidents ? "alert-row" : "" },
        el("td", {}, el("button", { class: "link", onclick: guard(() => openChecks(row.service_id, row.name)) }, row.name)),
        el("td", {}, uptimeBadge(row.uptime_percent)),
        el("td", {}, String(row.total_checks)),
        el("td", {}, String(row.failed_checks)),
        el("td", {}, fmtNum(row.avg_latency_ms)),
        el("td", {}, fmtNum(row.p95_latency_ms)),
        el("td", {}, String(row.incidents_in_period)),
        el("td", {}, row.open_incidents ? badge("ІНЦИДЕНТ", "bad") : badge("OK", "good")),
      ),
    ),
  );
  $("#dashboard-empty").hidden = rows.length > 0;
}

/* ---------- services ---------- */

async function loadSubscriptions() {
  const subscriptions = await api("/subscriptions");
  state.subscribed = new Set(subscriptions.map((item) => item.service_id));
}

async function toggleSubscription(serviceId, button) {
  if (state.subscribed.has(serviceId)) {
    await api(`/services/${serviceId}/subscription`, { method: "DELETE" });
    state.subscribed.delete(serviceId);
  } else {
    await api(`/services/${serviceId}/subscription`, { method: "PUT", body: { notify_on_incident: true } });
    state.subscribed.add(serviceId);
  }
  button.textContent = state.subscribed.has(serviceId) ? "Відписатись" : "Підписатись";
}

function serviceRow(service) {
  const mine = state.user.role === "owner" && service.owner_id === state.user.id;
  const broken = service.expected_status !== 200;

  const subscribeButton = el("button", {}, state.subscribed.has(service.id) ? "Відписатись" : "Підписатись");
  subscribeButton.addEventListener("click", guard(() => toggleSubscription(service.id, subscribeButton)));
  const actions = el("td", { class: "actions" }, subscribeButton);

  const row = el(
    "tr",
    {},
    el("td", {}, el("button", { class: "link", onclick: guard(() => openChecks(service.id, service.name)) }, service.name)),
    el("td", { class: "mono" }, service.url),
    el("td", {}, `${service.interval_seconds} с / ${service.failure_threshold}`),
    el("td", {}, broken ? badge(`очікує ${service.expected_status}`, "warn") : String(service.expected_status)),
    actions,
  );

  if (mine) {
    actions.append(
      el(
        "button",
        {
          class: broken ? "primary" : "danger-soft",
          onclick: guard(async () => {
            const updated = await api(`/services/${service.id}`, {
              method: "PATCH",
              body: { expected_status: broken ? 200 : 418 },
            });
            toast(broken ? "Очікуваний статус відновлено" : "Збій імітовано: очікується статус 418");
            row.replaceWith(serviceRow(updated));
          }),
        },
        broken ? "Відновити" : "Імітувати збій",
      ),
      el(
        "button",
        {
          class: "danger",
          onclick: guard(async () => {
            if (!window.confirm(`Видалити сервіс «${service.name}»?`)) return;
            await api(`/services/${service.id}`, { method: "DELETE" });
            row.remove();
          }),
        },
        "Видалити",
      ),
    );
  }
  return row;
}

async function loadServices(reset) {
  if (reset) {
    views.services.cursor = null;
    $("#services-body").replaceChildren();
  }
  const page = await api("/services", {
    params: { q: $("#search").value.trim(), limit: 15, cursor: views.services.cursor },
  });
  page.items.forEach((service) => state.names.set(service.id, service.name));
  $("#services-body").append(...page.items.map(serviceRow));
  views.services.cursor = page.next_cursor;
  $("#services-more").hidden = !page.next_cursor;
}

/* ---------- incidents ---------- */

async function serviceName(serviceId) {
  if (!state.names.has(serviceId)) {
    const service = await api(`/services/${serviceId}`);
    state.names.set(serviceId, service.name);
  }
  return state.names.get(serviceId);
}

async function loadIncidents(reset) {
  if (reset) views.incidents.cursor = null;
  const page = await api("/incidents", {
    params: { status: $("#incident-status").value, limit: 15, cursor: views.incidents.cursor },
  });
  const names = await Promise.all(page.items.map((item) => serviceName(item.service_id)));
  const rows = page.items.map((item, index) =>
    el(
      "tr",
      {},
      el("td", {}, names[index]),
      el("td", {}, item.status === "open" ? badge("відкритий", "bad") : badge("закритий", "good")),
      el("td", {}, fmtTime(item.opened_at)),
      el("td", {}, fmtTime(item.closed_at)),
      el("td", {}, fmtDuration(item.duration_seconds)),
    ),
  );
  if (reset) $("#incidents-body").replaceChildren(...rows);
  else $("#incidents-body").append(...rows);
  views.incidents.cursor = page.next_cursor;
  $("#incidents-more").hidden = !page.next_cursor;
}

/* ---------- checks dialog ---------- */

async function loadChecks() {
  const page = await api(`/services/${checksTarget}/checks`, {
    params: { status: $("#checks-status").value, limit: 20 },
  });
  $("#checks-body").replaceChildren(
    ...page.items.map((check) =>
      el(
        "tr",
        {},
        el("td", {}, fmtTime(check.checked_at)),
        el("td", {}, check.status === "up" ? badge("UP", "good") : badge("DOWN", "bad")),
        el("td", {}, fmtNum(check.http_status)),
        el("td", {}, fmtNum(check.latency_ms)),
        el("td", {}, check.error ?? "-"),
      ),
    ),
  );
}

async function openChecks(serviceId, name) {
  checksTarget = serviceId;
  $("#checks-title").textContent = `Перевірки: ${name}`;
  const dialog = $("#checks-dialog");
  if (!dialog.open) dialog.showModal();
  await loadChecks();
}

/* ---------- users (owner only) ---------- */

async function loadUsers() {
  const page = await api("/users", { params: { limit: 100 } });
  $("#users-body").replaceChildren(
    ...page.items.map((user) => {
      const isSelf = user.id === state.user.id;
      const target = user.role === "owner" ? "viewer" : "owner";
      return el(
        "tr",
        {},
        el("td", {}, user.email),
        el("td", {}, badge(user.role, user.role === "owner" ? "good" : "muted")),
        el(
          "td",
          {},
          el(
            "button",
            {
              disabled: isSelf,
              onclick: guard(async () => {
                await api(`/users/${user.id}/role`, { method: "PATCH", body: { role: target } });
                toast(`Роль змінено на ${target}`);
                await loadUsers();
              }),
            },
            isSelf ? "це ви" : `Зробити ${target}`,
          ),
        ),
      );
    }),
  );
}

/* ---------- wiring ---------- */

function debounce(handler, delay) {
  let pending = null;
  return (...args) => {
    clearTimeout(pending);
    pending = setTimeout(() => handler(...args), delay);
  };
}

function wire() {
  $("#login-form").addEventListener("submit", guard(async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    await login(form.get("email"), form.get("password"));
  }));

  $("#register").addEventListener("click", guard(async () => {
    const form = new FormData($("#login-form"));
    await api("/auth/register", {
      method: "POST",
      body: { email: form.get("email"), password: form.get("password") },
    });
    toast("Користувача створено з роллю viewer");
    await login(form.get("email"), form.get("password"));
  }));

  $("#logout").addEventListener("click", logout);

  for (const button of document.querySelectorAll("#tabs button")) {
    button.addEventListener("click", guard(() => showTab(button.dataset.tab)));
  }

  $("#period").addEventListener("change", guard(loadDashboard));
  $("#search").addEventListener("input", debounce(guard(() => loadServices(true)), 300));
  $("#services-more").addEventListener("click", guard(() => loadServices(false)));
  $("#incident-status").addEventListener("change", guard(() => loadIncidents(true)));
  $("#incidents-more").addEventListener("click", guard(() => loadIncidents(false)));
  $("#checks-status").addEventListener("change", guard(loadChecks));
  $("#checks-close").addEventListener("click", () => $("#checks-dialog").close());

  $("#service-form").addEventListener("submit", guard(async (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    const created = await api("/services", {
      method: "POST",
      body: {
        name: form.get("name"),
        url: form.get("url"),
        interval_seconds: Number(form.get("interval_seconds")),
        timeout_seconds: Number(form.get("timeout_seconds")),
        failure_threshold: Number(form.get("failure_threshold")),
        expected_status: Number(form.get("expected_status")),
      },
    });
    toast(`Сервіс «${created.name}» створено`);
    event.target.reset();
    await loadServices(true);
  }));
}

async function boot() {
  wire();
  if (state.token) {
    try {
      await enterApp();
      return;
    } catch {
      logout();
    }
  }
  $("#auth").hidden = false;
}

boot();