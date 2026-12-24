import { request, saveAll } from "./api.js";
import { monthCalendar, trendSection } from "./charts.js";
import { h, message, radioPills, table } from "./dom.js";
import { DAYS, SEVERITY_COLORS, addDays, dayStart, formatWhen, isoDay, textColor } from "./logic.js";

const OTHER = "Something else";
const SYMPTOMS = {
  Headache: "🤕", Fever: "🤒", Cough: "😷", "Runny nose": "🤧", "Sore throat": "🧣", Nausea: "🤢",
  "Stomach ache": "😖", Dizziness: "💫", Tiredness: "😴", "Body ache": "💪", [OTHER]: "✏️",
};
const NOTES = [
  "Nothing hurts today. Go and enjoy it.",
  "Your body had a good day. Be proud of it.",
  "Days like this are worth noticing. This one's yours.",
  "You feel like yourself today. Do something you love with it.",
  "A good day deserves a smile, so here's one for you.",
];
const PAGES = { current: ["💚 Current", currentPage], charts: ["📈 Charts", chartsPage], logs: ["📋 Logs", logsPage] };

const app = document.getElementById("app");
// sessionStorage survives a refresh but is cleared when the tab closes, which is safer on a shared computer.
const session = sessionStorage;
let checkIn; // kept while moving between pages, so a half-filled form isn't lost

async function api(method, path, body) {
  const token = session.getItem("token");
  const answer = await request(method, path, body, token);
  // Ignore a late answer that belongs to an earlier login.
  if (answer.expired && token === session.getItem("token")) logOut(answer.error);
  return answer;
}

const myPath = () => `/api/patients/${encodeURIComponent(session.getItem("patient_id"))}`;

function logOut(notice) {
  session.clear();
  checkIn = undefined;
  document.querySelector("dialog")?.remove();
  loginPage(notice);
}

function loginPage(notice) {
  const form = (path, label, hint) => {
    const status = h("div");
    const button = h("button", { class: "primary" }, label);
    const id = h("input", { name: "patient_id", maxlength: 50, required: true, autocomplete: "username" });
    const password = h("input", { name: "password", type: "password", required: true, autocomplete: hint ? "new-password" : "current-password" });
    return h("form", { class: "card", onsubmit: async (event) => {
      event.preventDefault();
      button.disabled = true;
      const { data, error } = await request("POST", path, { patient_id: id.value, password: password.value });
      button.disabled = false;
      if (error) return status.replaceChildren(message("error", error));
      session.setItem("token", data.token);
      session.setItem("patient_id", data.patient_id);
      render();
    } }, h("h2", {}, label), h("label", {}, "Patient ID", id), h("label", {}, "Password", password, hint && h("small", {}, hint)), button, status);
  };
  app.className = "";
  app.replaceChildren(h("main", {},
    h("h1", {}, "HealthTrack"),
    h("p", { class: "caption" }, "Track your symptoms and share them with your doctor."),
    notice && message("warning", notice),
    h("div", { class: "columns" }, form("/api/login", "Log in"), form("/api/register", "Create account", "At least 8 characters"))));
}

function logTable(logs) {
  if (!logs.length) return message("info", "No symptoms logged yet.");
  return table(["When", "Symptom", "Severity"], logs.map((log) => [
    formatWhen(new Date(log.logged_at)), log.description,
    h("td", { style: { background: SEVERITY_COLORS[log.severity - 1], color: textColor(log.severity) } }, `${log.severity} / 10`),
  ]));
}

function heartNote(today, healthyDays) {
  const count = healthyDays.filter((day) => day >= addDays(today, -DAYS)).length;
  const [title, text] = healthyDays.includes(today)
    ? [NOTES[Math.round(Date.parse(today) / 86_400_000) % NOTES.length], `Today is saved as a healthy day. That makes ${count} in the last ${DAYS} days.`]
    : ["Glad you're feeling better.", "You logged a symptom earlier today, so today stays a symptom day in your history."];
  const dialog = h("dialog", { "aria-labelledby": "heart-title", onclose: () => dialog.remove() },
    h("img", { src: "/heart.svg", alt: "A smiling green heart", width: 180, height: 162 }),
    h("h2", { id: "heart-title" }, title), h("p", {}, text),
    h("button", { onclick: () => dialog.close() }, "Close"));
  document.body.append(dialog);
  dialog.showModal();
}

function buildCheckIn() {
  const status = h("div", { "aria-live": "polite" });
  const description = h("textarea", { maxlength: 500, rows: 2, placeholder: "e.g. Tingling in my left hand" });
  const symptoms = Object.entries(SYMPTOMS).map(([name, emoji]) => {
    const box = h("input", { type: "checkbox", onchange: update });
    const severity = radioPills(`How bad is ${name === OTHER ? "it" : `the ${name.toLowerCase()}`}? 1 is mild, 10 is the worst.`,
      SEVERITY_COLORS.map((_, i) => i + 1), { className: "severity", styleFor: (n) => ({ background: SEVERITY_COLORS[n - 1], color: textColor(n) }) });
    const details = h("div", { hidden: true }, name === OTHER ? h("label", {}, "Describe it in your own words", description) : null, severity);
    return { name, box, details, pill: h("label", { class: "pill" }, box, h("span", {}, `${emoji} ${name}`)),
      get severity() { return Number(severity.querySelector(":checked")?.value); },
      clear() {
        box.checked = false;
        for (const radio of severity.querySelectorAll("input")) radio.checked = false;
        if (name === OTHER) description.value = "";
      } };
  });
  const today = isoDay(new Date());
  const current = h("input", { type: "checkbox", onchange: update });
  const happenedAt = h("input", { type: "datetime-local", min: `${addDays(today, -DAYS)}T00:00`, max: `${today}T23:59` });
  const dateRow = h("label", {}, `Date and time it happened (up to ${DAYS} days ago)`, happenedAt);

  function update() {
    for (const symptom of symptoms) symptom.details.hidden = !symptom.box.checked;
    dateRow.hidden = current.checked;
  }

  function whatIsMissing(chosen) {
    if (!chosen.length) return "Tap at least one symptom first.";
    const unrated = chosen.filter((symptom) => !symptom.severity).map((symptom) => symptom.name.toLowerCase());
    if (unrated.length) return `Tap a number to say how bad it is: ${unrated.join(", ")}.`;
    if (!current.checked) {
      const day = happenedAt.value.slice(0, 10), now = isoDay(new Date());
      if (!day || day < addDays(now, -DAYS) || day > now) return `Pick a date and time within the past ${DAYS} days, or turn on "Current symptom".`;
    }
  }

  async function save() {
    const chosen = symptoms.filter((symptom) => symptom.box.checked);
    const problem = whatIsMissing(chosen);
    if (problem) return status.replaceChildren(message("error", problem));
    const when = current.checked ? {} : { logged_at: new Date(happenedAt.value).toISOString() };
    const entries = chosen.map(({ name, severity }) => ({ description: name === OTHER ? description.value : name, severity, ...when }));
    form.disabled = true; // no double saves, and no edits to entries already on their way
    const { saved, error } = await saveAll(entries, (entry) => api("POST", "/api/symptoms", entry));
    form.disabled = false;
    chosen.slice(0, saved.length).forEach((symptom) => symptom.clear());
    if (!error) happenedAt.value = "";
    update();
    const done = saved.length ? `Saved: ${saved.join(", ")}.` : "";
    status.replaceChildren(message(error ? "error" : "success", error ? `${done && `${done} The rest may not be saved. `}${error}` : done));
  }

  async function markHealthy() {
    form.disabled = true;
    const { data, error } = await api("POST", "/api/healthy-days");
    const history = data && await api("GET", `${myPath()}/symptoms`);
    form.disabled = false;
    const problem = error ?? history.error;
    status.replaceChildren(...(problem ? [message("error", problem)] : []));
    if (!problem) heartNote(data.day, history.data.healthy_days);
  }

  const form = h("fieldset", { class: "card check-in" },
    h("button", { class: "healthy", onclick: markHealthy }, "💚 No symptoms, I feel healthy"),
    h("fieldset", { class: "pills" }, h("legend", {}, "Tap everything you feel"), symptoms.map((symptom) => symptom.pill)),
    symptoms.map((symptom) => symptom.details),
    h("label", { class: "check" }, current, "Current symptom (happening right now)"),
    dateRow,
    h("button", { class: "primary", onclick: save }, "Save log"));
  return h("div", {}, form, status);
}

function currentPage(main) {
  checkIn ??= buildCheckIn();
  main.append(h("h1", {}, "How are you feeling?"), checkIn);
}

async function withHistory(main, title, show) {
  main.append(h("h1", {}, title));
  const { data, error } = await api("GET", `${myPath()}/symptoms`);
  main.append(...(error ? [message("error", error)] : show(data)));
}

function chartsPage(main) {
  return withHistory(main, "Your charts", ({ logs, healthy_days }) =>
    [monthCalendar(logs, healthy_days), trendSection(logs, (query) => api("GET", `${myPath()}/severity-trend${query}`))]);
}

function logsPage(main) {
  return withHistory(main, "Your symptom log", ({ logs }) => [logTable(logs), shareSection()]);
}

function shareSection() {
  const content = h("div"), status = h("div");

  function show(token) {
    const change = (action) => async (event) => {
      event.target.disabled = true;
      const { data, error } = await api("POST", "/api/share", { action });
      event.target.disabled = false;
      status.replaceChildren(...(error ? [message("error", error)] : []));
      if (!error) show(data.share_token);
    };
    if (!token) {
      return content.replaceChildren(
        h("p", {}, "Create a private link your doctor can open to see your symptom history. You can turn it off any time."),
        h("button", { onclick: change("new") }, "Create share link"));
    }
    const link = h("input", { readonly: true, "aria-label": "Share link", value: `${location.origin}/?share=${token}`, onfocus: () => link.select() });
    const copy = h("button", { onclick: async () => {
      try {
        await navigator.clipboard.writeText(link.value);
        copy.textContent = "Copied";
      } catch {
        link.focus(); // selects the link so it can be copied by hand
      }
    } }, "Copy");
    content.replaceChildren(
      h("p", {}, "Your doctor can see your symptom history (read-only) at this private link:"),
      h("div", { class: "row" }, link, copy),
      h("div", { class: "row" }, h("button", { onclick: change("new") }, "Make a new link"), h("button", { onclick: change("stop") }, "Stop sharing")));
  }

  api("GET", "/api/me").then(({ data, error }) => (error ? status.replaceChildren(message("error", error)) : show(data.share_token)));
  return h("section", {}, h("h2", {}, "Share with your doctor"), content, status);
}

async function doctorPage(shareToken) {
  const path = `/api/shared/${encodeURIComponent(shareToken)}`;
  const main = h("main", {}, h("h1", {}, "Symptom report"));
  app.replaceChildren(main);
  const { data, error } = await request("GET", path);
  if (error) return main.append(message("error", error));
  main.append(
    h("p", { class: "caption" }, `${data.count} entries from patient ${data.patient_id}, shared read-only through HealthTrack.`),
    monthCalendar(data.logs, data.healthy_days),
    trendSection(data.logs, (query) => request("GET", path + query)),
    h("h2", {}, "All entries"), logTable(data.logs));
}

function render() {
  const shareToken = new URLSearchParams(location.search).get("share");
  if (shareToken) return doctorPage(shareToken);
  if (!session.getItem("token")) return loginPage();
  const name = Object.hasOwn(PAGES, location.hash.slice(1)) ? location.hash.slice(1) : "current";
  const main = h("main"); // a new element each time, so a slow page can't draw over the next one
  app.className = "with-sidebar";
  app.replaceChildren(
    h("aside", {},
      h("nav", { "aria-label": "Pages" }, Object.entries(PAGES).map(([page, [label]]) => h("a", { href: `#${page}`, "aria-current": page === name ? "page" : null }, label))),
      h("p", {}, "Logged in as ", h("b", {}, session.getItem("patient_id"))),
      h("button", { onclick: async () => {
        const token = session.getItem("token");
        logOut();
        await request("POST", "/api/logout", undefined, token);
      } }, "Log out")),
    main);
  PAGES[name][1](main);
}

addEventListener("hashchange", () => {
  render();
  document.querySelector("aside a[aria-current]")?.focus(); // the pressed link was rebuilt, so keep the keyboard's place
});
render();
