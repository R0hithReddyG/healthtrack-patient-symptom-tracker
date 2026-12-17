import assert from "node:assert/strict";
import { request as rawRequest } from "node:http";
import { afterEach, beforeEach, test } from "node:test";
import { createDashboard } from "../dashboard_server.js";
import * as store from "../healthtrack.js";
import { createApp } from "../server.js";
import { addDays, dayStart, isoDay } from "../web/logic.js";

const PASSWORD = "secret-pass";
let db, server, base;

const listen = (app) => new Promise((resolve) => app.listen(0, "127.0.0.1", () => resolve(`http://127.0.0.1:${app.address().port}`)));
const today = () => isoDay(new Date());
function localNoon(daysAgo = 0) {
  const date = dayStart(today(), -daysAgo);
  date.setHours(12);
  return date;
}

beforeEach(async () => {
  db = store.connect(":memory:");
  server = createApp(db);
  base = await listen(server);
});
afterEach(() => {
  server.close();
  server.closeAllConnections();
  db.close();
});

async function call(method, path, { body, token } = {}) {
  const response = await fetch(base + path, {
    method, headers: token ? { Authorization: `Bearer ${token}` } : {}, body: body && JSON.stringify(body),
  });
  return { status: response.status, body: await response.json() };
}

async function register(patient_id = "P-1001") {
  const { status, body } = await call("POST", "/api/register", { body: { patient_id, password: PASSWORD } });
  assert.equal(status, 201);
  return body.token;
}

async function assertError(answer, status, text) {
  const { status: actual, body } = await answer;
  assert.equal(actual, status, JSON.stringify(body));
  assert.ok((body.error + JSON.stringify(body.details ?? "")).includes(text), JSON.stringify(body));
}

test("register", async () => {
  const token = await register("P-1001");
  assert.equal((await call("GET", "/api/me", { token })).body.patient_id, "P-1001");
  const signUp = (patient_id, password) => call("POST", "/api/register", { body: { patient_id, password } });
  await assertError(signUp("p-1001", PASSWORD), 409, "already registered");
  await assertError(signUp("P-2", "short"), 400, "at least 8 characters");
  await assertError(signUp("  ", PASSWORD), 400, "1 to 50 characters");
  await assertError(signUp(5, PASSWORD), 400, "Patient ID is required");
  const racers = await Promise.all([signUp("P-3", PASSWORD), signUp("P-3", PASSWORD)]);
  assert.deepEqual(racers.map((answer) => answer.status).sort(), [201, 409]);
});

test("login", async () => {
  await register("P-1001");
  const login = (patient_id, password) => call("POST", "/api/login", { body: { patient_id, password } });
  assert.equal((await login("p-1001", PASSWORD)).body.patient_id, "P-1001");
  await assertError(login("P-1001", "wrong-pass"), 401, "Wrong patient ID or password.");
  await assertError(login("nobody", PASSWORD), 401, "Wrong patient ID or password.");
});

test("logout ends the session", async () => {
  const token = await register();
  assert.deepEqual((await call("POST", "/api/logout", { token })).body, { message: "Logged out." });
  await assertError(call("GET", "/api/me", { token }), 401, "Not logged in");
});

test("me", async () => {
  const token = await register("P-1001");
  assert.deepEqual((await call("GET", "/api/me", { token })).body, { patient_id: "P-1001", share_token: null });
  await assertError(call("GET", "/api/me"), 401, "Not logged in");
});

test("adding a symptom validates input", async () => {
  const token = await register();
  const add = (body) => call("POST", "/api/symptoms", { body, token });
  const { status, body } = await add({ description: " Headache ", severity: 5 });
  assert.equal(status, 201);
  assert.deepEqual([body.message, body.entry.description, body.entry.severity], ["Symptom entry saved.", "Headache", 5]);

  const past = { description: "Old fever", severity: 5, logged_at: localNoon(30).toISOString() };
  const saved = await add(past);
  assert.equal(saved.status, 201);
  assert.equal(Date.parse(saved.body.entry.logged_at), localNoon(30).getTime());

  for (const [bad, text] of [
    [{ description: "  ", severity: 5 }, "Description must not be empty."],
    [{ description: "Cough", severity: 0 }, "Severity must be between 1 and 10."],
    [{ description: "Cough", severity: 11 }, "Severity must be between 1 and 10."],
    [{ description: "Cough", severity: "5" }, "whole number from 1 to 10"],
    [{ ...past, logged_at: localNoon(31).toISOString() }, "Date must be within the past 30 days."],
    [{ ...past, logged_at: "0001-01-01T00:00:00Z" }, "Date must be within the past 30 days."],
    [{ ...past, logged_at: localNoon(-1).toISOString() }, "Date and time must not be in the future."],
    [{ ...past, logged_at: "2026-12-19T12:00:00" }, "timezone"],
    [{ ...past, logged_at: "2026-02-31T12:00:00Z" }, "timezone"],
    [{ ...past, logged_at: 5 }, "timezone"],
  ]) await assertError(add(bad), 400, text);
  await assertError(call("POST", "/api/symptoms", { body: { description: "Cough", severity: 5 } }), 401, "Not logged in");
});

test("symptoms are listed oldest first, to their owner only", async () => {
  const token = await register("P-1001");
  await register("P-2002");
  for (const [day, description] of [[5, "Fever"], [1, "Headache"], [3, "Cough"], [2, "Nausea"], [4, "Fatigue"]]) {
    store.addLog(db, "P-1001", description, day, new Date(Date.UTC(2026, 11, day)));
  }
  const { body } = await call("GET", "/api/patients/p-1001/symptoms", { token });
  assert.equal(body.count, 5);
  assert.deepEqual(body.logs.map((log) => log.description), ["Headache", "Nausea", "Cough", "Fatigue", "Fever"]);
  await assertError(call("GET", "/api/patients/P-2002/symptoms", { token }), 403, "your own");
  await assertError(call("GET", "/api/patients/nobody/symptoms", { token }), 403, "your own");
});

test("severity trend covers the last 30 days", async () => {
  const token = await register("P-1001"), path = "/api/patients/P-1001/severity-trend";
  for (const [daysAgo, severity] of [[40, 10], [31, 9], [30, 8], [2, 4], [2, 7], [0, 3]]) store.addLog(db, "P-1001", "Headache", severity, localNoon(daysAgo));
  const trend = async (query = "") => (await call("GET", path + query, { token })).body.trend;
  assert.deepEqual(await trend(), [
    { day: addDays(today(), -30), avg_severity: 8, entries: 1 },
    { day: addDays(today(), -2), avg_severity: 5.5, entries: 2 },
    { day: today(), avg_severity: 3, entries: 1 },
  ]);
  store.addLog(db, "P-1001", "Cough", 10, localNoon(2));
  assert.deepEqual(await trend("?symptom=cough"), [{ day: addDays(today(), -2), avg_severity: 10, entries: 1 }]);
  assert.deepEqual((await trend("?by_symptom=true")).map((row) => [row.symptom, row.avg_severity]),
    [["Cough", 10], ["Headache", 8], ["Headache", 5.5], ["Headache", 3]]);
  await assertError(call("GET", `${path}?days=0`, { token }), 400, "1 to 365");
});

test("sharing: the doctor sees a read-only report until it is turned off", async () => {
  const token = await register("P-1001");
  store.addLog(db, "P-1001", "Fever", 6, localNoon(1));
  store.addLog(db, "P-1001", "Headache", 4, localNoon(3));
  const share = async (action) => (await call("POST", "/api/share", { token, body: { action } })).body.share_token;
  const first = await share("new"), second = await share("new");
  assert.equal((await call("GET", "/api/me", { token })).body.share_token, second);
  await assertError(call("GET", `/api/shared/${first}`), 404, "invalid or has been turned off");

  const { body } = await call("GET", `/api/shared/${second}`);
  assert.equal(body.patient_id, "P-1001");
  assert.deepEqual(body.logs.map((log) => log.description), ["Headache", "Fever"]);
  assert.deepEqual(body.trend.map((row) => row.avg_severity), [4, 6]);
  assert.deepEqual((await call("GET", `/api/shared/${second}?symptom=Fever`)).body.trend.map((row) => row.avg_severity), [6]);

  assert.equal(await share("stop"), null);
  await assertError(call("GET", `/api/shared/${second}`), 404, "invalid or has been turned off");
  await assertError(call("POST", "/api/share", { token, body: { action: "other" } }), 400, "'new' or 'stop'");
});

test("healthy day", async () => {
  const token = await register("P-1001");
  const healthyDays = async () => (await call("GET", "/api/patients/P-1001/symptoms", { token })).body.healthy_days;
  for (let i = 0; i < 2; i++) assert.equal((await call("POST", "/api/healthy-days", { token })).status, 201);
  assert.deepEqual(await healthyDays(), [today()]);
  store.addLog(db, "P-1001", "Fever", 6, localNoon());
  assert.deepEqual(await healthyDays(), []);
  await assertError(call("POST", "/api/healthy-days"), 401, "Not logged in");
});

test("bad requests get a clear JSON error, and the server keeps running", async () => {
  const send = async (body) => {
    const response = await fetch(`${base}/api/login`, { method: "POST", body });
    return { status: response.status, body: await response.json() };
  };
  await assertError(send("{oops"), 400, "valid JSON");
  await assertError(send("[]"), 400, "JSON object");
  await assertError(send("x".repeat(200_000)), 413, "too large");
  await assertError(call("GET", "/api/nothing"), 404, "Not found");
  await assertError(call("GET", "/api/login"), 405, "not allowed");
  await assertError(call("GET", "/api/shared/%zz"), 400, "isn't valid");
});

test("only the page files are served", async () => {
  const home = await fetch(base);
  assert.equal(home.status, 200);
  assert.match(home.headers.get("content-security-policy"), /default-src 'self'/);
  for (const path of ["/patient.js", "/api.js", "/charts.js", "/dom.js", "/logic.js", "/style.css", "/heart.svg"]) assert.equal((await fetch(base + path)).status, 200, path);
  for (const path of ["/healthtrack.db", "/server.js", "/%2e%2e/healthtrack.db", "/dashboard.html", "/api/patients"]) assert.equal((await fetch(base + path)).status, 404, path);
});

test("dashboard lists every patient, but only to this computer", async () => {
  await register("P-1001");
  store.addLog(db, "P-1001", "Fever", 6, localNoon(1));
  const dashboard = createDashboard(db), address = await listen(dashboard);
  const get = async (path) => (await fetch(address + path)).json();
  try {
    assert.deepEqual(await get("/api/patients"), { patients: ["P-1001"] });
    assert.equal((await get("/api/patients/P-1001/symptoms")).count, 1);
    assert.equal((await get("/api/patients/P-1001/severity-trend?by_symptom=true")).trend[0].symptom, "Fever");
    for (const path of ["/", "/dashboard.js", "/api.js", "/charts.js", "/dom.js", "/logic.js", "/style.css", "/heart.svg"]) assert.equal((await fetch(address + path)).status, 200, path);
    const status = await new Promise((resolve, reject) => rawRequest(`${address}/api/patients`, { headers: { Host: "evil.example" } },
      (res) => resolve(res.resume().statusCode)).on("error", reject).end());
    assert.equal(status, 403);
  } finally {
    dashboard.close();
    dashboard.closeAllConnections();
  }
});
