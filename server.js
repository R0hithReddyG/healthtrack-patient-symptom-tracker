import { randomBytes } from "node:crypto";
import * as store from "./healthtrack.js";
import { HttpError, invalidRequest, serve } from "./http.js";
import { isoDay } from "./web/logic.js";

const FILES = {
  "/": "patient.html", "/patient.js": "patient.js", "/api.js": "api.js", "/charts.js": "charts.js", "/dom.js": "dom.js",
  "/logic.js": "logic.js", "/style.css": "style.css", "/heart.svg": "heart.svg",
};

function parseLoggedAt(value) {
  if (value === undefined || value === null) return undefined;
  const parts = typeof value === "string"
    && value.match(/^(\d{4})-(\d\d)-(\d\d)T\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$/);
  const date = new Date(parts ? value : NaN);
  // JavaScript turns 31 February into 3 March, so check that the day really exists.
  const dayExists = parts && new Date(Date.UTC(parts[1], parts[2] - 1, parts[3])).getUTCDate() === Number(parts[3]);
  if (isNaN(date) || !dayExists) throw invalidRequest({ logged_at: "Must be a date and time with a timezone, such as 2026-12-19T09:30:00Z." });
  return date;
}

async function credentials(json) {
  const { patient_id, password } = await json();
  const details = {};
  if (typeof patient_id !== "string") details.patient_id = "Patient ID is required and must be text.";
  if (typeof password !== "string") details.password = "Password is required and must be text.";
  if (Object.keys(details).length) throw invalidRequest(details);
  return { patientId: patient_id.trim(), password };
}

const flag = (query, name) => ["true", "1"].includes(query.get(name)?.toLowerCase());

export function createApp(db) {
  function currentPatient(token) {
    const patientId = token && store.sessionPatient(db, token);
    if (!patientId) throw new HttpError(401, "Not logged in, or your session expired. Log in, then send the token as 'Authorization: Bearer <token>'.");
    return patientId;
  }

  // The same answer for someone else's ID and one that doesn't exist, so nobody can find out which IDs are real.
  function ownPatient(token, requestedId) {
    const me = currentPatient(token);
    if (store.getPatient(db, requestedId)?.patient_id !== me) throw new HttpError(403, "You can only view your own symptom logs.");
    return me;
  }

  return serve([
    ["POST", /^\/api\/register$/, async ({ json }) => {
      const { patientId, password } = await credentials(json);
      const length = [...patientId].length;
      if (length < 1 || length > 50) throw new HttpError(400, "Patient ID must be 1 to 50 characters.");
      if ([...password].length < 8) throw new HttpError(400, "Password must be at least 8 characters.");
      const hash = await store.hashPassword(password);
      if (store.getPatient(db, patientId)) throw new HttpError(409, "That patient ID is already registered.");
      store.createPatient(db, patientId, hash);
      return [201, { message: "Account created.", patient_id: patientId, token: store.createSession(db, patientId) }];
    }],

    ["POST", /^\/api\/login$/, async ({ json }) => {
      const { patientId, password } = await credentials(json);
      const patient = store.getPatient(db, patientId);
      if (!patient || !await store.checkPassword(patient.password_hash, password)) throw new HttpError(401, "Wrong patient ID or password.");
      return [200, { message: "Logged in.", patient_id: patient.patient_id, token: store.createSession(db, patient.patient_id) }];
    }],

    ["POST", /^\/api\/logout$/, ({ token }) => {
      if (token) store.deleteSession(db, token);
      return [200, { message: "Logged out." }];
    }],

    ["GET", /^\/api\/me$/, ({ token }) => {
      const patientId = currentPatient(token);
      return [200, { patient_id: patientId, share_token: store.getPatient(db, patientId).share_token }];
    }],

    ["POST", /^\/api\/symptoms$/, async ({ token, json }) => {
      const patientId = currentPatient(token);
      const { description, severity, logged_at } = await json();
      const loggedAt = parseLoggedAt(logged_at);
      const errors = store.validateEntry(description, severity, loggedAt);
      if (Object.keys(errors).length) throw new HttpError(400, "Invalid symptom entry.", errors);
      return [201, { message: "Symptom entry saved.", entry: store.addLog(db, patientId, description.trim(), severity, loggedAt) }];
    }],

    ["POST", /^\/api\/healthy-days$/, ({ token }) => {
      const patientId = currentPatient(token), day = isoDay(new Date());
      store.addHealthyDay(db, patientId, day);
      return [201, { message: "Healthy day saved.", day }];
    }],

    ["GET", /^\/api\/patients\/([^/]+)\/symptoms$/, ({ token, params }) => [200, store.history(db, ownPatient(token, params[0]))]],

    ["GET", /^\/api\/patients\/([^/]+)\/severity-trend$/, ({ token, params, query }) => {
      const patientId = ownPatient(token, params[0]);
      const days = Number(query.get("days") ?? 30);
      if (!Number.isInteger(days) || days < 1 || days > 365) throw invalidRequest({ days: "Days must be a whole number from 1 to 365." });
      const trend = store.severityTrend(db, patientId, { days, symptom: query.get("symptom"), bySymptom: flag(query, "by_symptom") });
      return [200, { patient_id: patientId, days, trend }];
    }],

    ["POST", /^\/api\/share$/, async ({ token, json }) => {
      const patientId = currentPatient(token);
      const { action } = await json();
      if (action !== "new" && action !== "stop") throw invalidRequest({ action: "Action must be 'new' or 'stop'." });
      const shareToken = action === "new" ? randomBytes(24).toString("base64url") : null;
      store.setShareToken(db, patientId, shareToken);
      return [200, { message: shareToken ? "New share link created. Older links no longer work." : "Sharing turned off.", share_token: shareToken }];
    }],

    ["GET", /^\/api\/shared\/([^/]+)$/, ({ params, query }) => {
      const patientId = store.patientForToken(db, params[0]);
      if (!patientId) throw new HttpError(404, "This share link is invalid or has been turned off.");
      const trend = store.severityTrend(db, patientId, { symptom: query.get("symptom"), bySymptom: flag(query, "by_symptom") });
      return [200, { ...store.history(db, patientId), trend }];
    }],
  ], FILES);
}

if (process.argv[1] === import.meta.filename) {
  const host = process.env.HOST || "127.0.0.1", port = process.env.PORT || 8000;
  createApp(store.connect(store.DB_PATH)).listen(port, host, () => console.log(`HealthTrack is running at http://${host}:${port}`));
}
