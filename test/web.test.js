import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { request, saveAll } from "../web/api.js";
import { AVERAGE, SEVERITY_COLORS, addDays, calendarDays, dayStart, lastWeek, symptomFrequency, symptomStyles, toCsv } from "../web/logic.js";

const TODAY = "2026-12-19";
function log(description, severity, daysAgo = 0) {
  const when = dayStart(TODAY, -daysAgo);
  when.setHours(12);
  return { description, severity, logged_at: when.toISOString() };
}

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });
const answerWith = (status, body) => { globalThis.fetch = async () => new Response(typeof body === "string" ? body : JSON.stringify(body), { status }); };
const failWith = (name) => { globalThis.fetch = async () => { throw Object.assign(new Error(), { name }); }; };

test("the calendar shows the worst severity and healthy days", () => {
  const days = calendarDays([log("Headache", 4), log("Fever", 9)], [addDays(TODAY, -1)], TODAY);
  assert.equal(days.length, 31);
  assert.deepEqual(days.slice(-3).map((day) => day.mark), ["", "♥", "9"]);
  assert.equal(days.at(-1).fill, SEVERITY_COLORS[8]);
  assert.equal(days.at(-1).note, "Headache 4, Fever 9");
  assert.equal(days.at(-1).weekday, 5); // a Saturday, counting from Monday = 0
  assert.equal(days[0].label, "19 Nov");
});

test("every symptom gets its own look", () => {
  const styles = symptomStyles(Array.from({ length: 30 }, (_, i) => log(`Symptom ${i}`, 5)));
  const looks = [...styles.values()];
  assert.equal(new Set(looks.map((look) => look.color + look.shape)).size, 31);
  assert.equal(new Set(looks.slice(0, 8).map((look) => look.color)).size, 8);
  assert.ok(styles.has(AVERAGE));
});

test("symptoms are counted together whatever their capital letters", () => {
  const rows = symptomFrequency([log("fever", 4, 3), log("FEVER", 8, 1), log("Cough", 9)]);
  assert.deepEqual(rows.map((row) => [row.symptom, row.times, row.avg, row.worst]), [["Fever", 2, 6, 8], ["Cough", 1, 9, 9]]);
  assert.equal(rows[0].last, log("", 1, 1).logged_at);
});

test("the last 7 days are compared with the 7 before", () => {
  assert.deepEqual(lastWeek([log("a", 9, 14), log("a", 4, 13), log("a", 6, 7), log("a", 7, 6), log("a", 9, 0)], TODAY), { avg: 8, change: 3 });
  assert.deepEqual(lastWeek([log("a", 7, 0)], TODAY), { avg: 7, change: null });
  assert.deepEqual(lastWeek([log("a", 7, 20)], TODAY), { avg: null, change: null });
});

test("the CSV can't run formulas and keeps commas, quotes and new lines", () => {
  assert.equal(toCsv([log("=1+1", 4), log('Sharp, "hot"\npain', 5)]),
    `when,description,severity\n2026-12-19 12:00:00,'=1+1,4\n2026-12-19 12:00:00,"Sharp, ""hot""\npain",5\n`);
});

test("the CSV guards every character that can start a formula", () => {
  for (const start of ["=", "+", "-", "@", "\t", "\r"]) assert.ok(toCsv([log(`${start}1`, 4)]).includes(`'${start}1`), JSON.stringify(start));
});

test("every kind of failure becomes a plain message", async () => {
  const errorFor = async (token) => (await request("GET", "/api/me", undefined, token)).error;
  failWith("TypeError");
  assert.match(await errorFor(), /Couldn't reach the HealthTrack server/);
  failWith("TimeoutError");
  assert.match(await errorFor(), /took too long/);
  answerWith(500, "<h1>broken</h1>");
  assert.match(await errorFor(), /Something went wrong on the server \(error 500\)/);
  answerWith(400, { error: "Invalid symptom entry.", details: { description: "Description must not be empty." } });
  assert.equal(await errorFor(), "Description must not be empty.");
  answerWith(401, { error: "Wrong patient ID or password." });
  assert.equal(await errorFor(), "Wrong patient ID or password.");
  assert.equal((await request("GET", "/api/me", undefined, "old-token")).expired, true);
});

test("if saving stops halfway, the caller knows what was saved", async () => {
  const entries = [{ description: "Headache" }, { description: "Fever" }, { description: "Cough" }];
  const sent = [];
  const post = async (entry) => { sent.push(entry.description); return entry.description === "Fever" ? { error: "No connection" } : { data: {} }; };
  assert.deepEqual(await saveAll(entries, post), { saved: ["Headache"], error: "No connection", expired: undefined });
  assert.deepEqual(sent, ["Headache", "Fever"]);
});
