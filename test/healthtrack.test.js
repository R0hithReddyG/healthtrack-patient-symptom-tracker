import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, test } from "node:test";
import * as store from "../healthtrack.js";
import { loadSample } from "../sample_data.js";
import { addDays, isoDay } from "../web/logic.js";

const HOUR = 60 * 60 * 1000;
let db;
beforeEach(() => { db = store.connect(":memory:"); });
afterEach(() => db.close());

test("stores five logs with unique timestamps and reads them back after reopening the file", () => {
  const folder = mkdtempSync(join(tmpdir(), "healthtrack-")), path = join(folder, "test.db");
  const start = Date.parse("2026-12-01T08:00:00Z");
  const entries = [["Headache", 4], ["Nausea", 6], ["Fatigue", 3], ["Dizziness", 7], ["Chest tightness", 9]];
  let file = store.connect(path);
  entries.forEach(([description, severity], i) => store.addLog(file, "P-1001", description, severity, new Date(start + i * HOUR)));
  store.addLog(file, "P-2002", "Cough", 2, new Date(start));
  file.close();
  file = store.connect(path);
  const logs = store.getLogs(file, "P-1001");
  file.close();
  rmSync(folder, { recursive: true });

  assert.deepEqual(logs.map((log) => [log.description, log.severity]), entries);
  assert.equal(new Set(logs.map((log) => log.logged_at)).size, 5);
  assert.equal(logs[0].logged_at, "2026-12-01T08:00:00.000000+00:00");
});

test("logs come back in time order whatever the insert order", () => {
  for (const day of [3, 1, 2]) store.addLog(db, "P-1001", `Day ${day}`, 5, new Date(Date.UTC(2026, 11, day)));
  assert.deepEqual(store.getLogs(db, "P-1001").map((log) => log.description), ["Day 1", "Day 2", "Day 3"]);
});

test("the time defaults to now", () => {
  const before = Date.now(), loggedAt = Date.parse(store.addLog(db, "P-1001", "Cough", 2).logged_at);
  assert.ok(before <= loggedAt && loggedAt <= Date.now());
});

test("validateEntry gives one message per bad field", () => {
  assert.deepEqual(store.validateEntry("Headache", 5), {});
  assert.deepEqual(store.validateEntry("  ", 5), { description: "Description must not be empty." });
  assert.deepEqual(store.validateEntry("x".repeat(501), 5), { description: "Description must be 500 characters or fewer." });
  assert.deepEqual(store.validateEntry("Headache", 11), { severity: "Severity must be between 1 and 10." });
  assert.deepEqual(Object.keys(store.validateEntry(null, true)), ["description", "severity"]);
});

test("the database rejects invalid rows even without validation", () => {
  for (const bad of [["P-1001", "Headache", 0], ["P-1001", "Headache", 11], ["P-1001", "Headache", 5.5],
    ["P-1001", "   ", 5], ["P-1001", "x".repeat(501), 5], ["", "Headache", 5], [null, "Headache", 5]]) {
    assert.throws(() => store.addLog(db, ...bad), /constraint failed/, JSON.stringify(bad));
  }
  assert.equal(db.prepare("SELECT COUNT(*) AS n FROM symptom_logs").get().n, 0);
});

test("patient IDs ignore capital letters", () => {
  store.createPatient(db, "P-1001", "hash");
  assert.throws(() => store.createPatient(db, "p-1001", "hash"), /UNIQUE/);
  assert.equal(store.getPatient(db, "p-1001").patient_id, "P-1001");
});

test("sessions store only a hash, expire, and stop when deleted", () => {
  const token = store.createSession(db, "P-1001");
  assert.equal(store.sessionPatient(db, token), "P-1001");
  assert.notEqual(db.prepare("SELECT token_hash FROM sessions").get().token_hash, token);
  store.deleteSession(db, token);
  assert.equal(store.sessionPatient(db, token), undefined);

  const old = store.createSession(db, "P-1001");
  db.prepare("UPDATE sessions SET created_at = ?").run(new Date(Date.now() - (store.SESSION_DAYS + 1) * 24 * HOUR).toISOString());
  assert.equal(store.sessionPatient(db, old), undefined);
});

test("passwords saved by the earlier Python version still work", async () => {
  // Made with Python's hashlib.scrypt(b"test1234", salt=bytes(16), n=2**15, r=8, p=1).
  const stored = "00000000000000000000000000000000$1c339c8aa35f672b2f670b422fe06d8acdaae50303cf47ab9d9504cb0f7fe2dbce3da12681cff36fb8258908b06c46005db85d97c2c55674f632a0c49b8fc9dd";
  assert.equal(await store.checkPassword(stored, "test1234"), true);
  assert.equal(await store.checkPassword(stored, "test1235"), false);
});

test("share tokens can be looked up until they are removed", () => {
  store.createPatient(db, "P-1001", "hash");
  assert.equal(store.patientForToken(db, "abc"), undefined);
  store.setShareToken(db, "P-1001", "abc");
  assert.equal(store.patientForToken(db, "abc"), "P-1001");
  store.setShareToken(db, "P-1001", null);
  assert.equal(store.patientForToken(db, "abc"), undefined);
});

test("a day with symptoms is not a healthy day", () => {
  const today = isoDay(new Date()), yesterday = addDays(today, -1);
  for (const day of [today, yesterday, yesterday]) store.addHealthyDay(db, "P-1001", day);
  assert.deepEqual(store.getHealthyDays(db, "P-1001"), [yesterday, today]);
  store.addLog(db, "P-1001", "Headache", 4);
  assert.deepEqual(store.getHealthyDays(db, "P-1001"), [yesterday]);
});

test("the sample profile can be reloaded but never replaces a real patient", async () => {
  let logs;
  for (let i = 0; i < 2; i++) {
    await loadSample(db);
    logs = store.getLogs(db, "test");
    for (const log of logs) assert.deepEqual(store.validateEntry(log.description, log.severity, new Date(log.logged_at)), {});
    const names = new Set(logs.map((log) => log.description));
    assert.ok(["Fever", "Cough", "Sore throat"].every((name) => names.has(name)));
    assert.ok(logs.length >= 18 && logs.length <= 66);
  }
  db.prepare("UPDATE patients SET password_hash = ?").run(await store.hashPassword("their own password"));
  await assert.rejects(loadSample(db), /belongs to someone else/);
  assert.deepEqual(store.getLogs(db, "test"), logs);
});
