import { createHash, randomBytes, scrypt, timingSafeEqual } from "node:crypto";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";
import { DatabaseSync } from "node:sqlite";
import { DAYS, addDays, dayStart, isoDay, symptomName } from "./web/logic.js";

export const DB_PATH = process.env.HEALTHTRACK_DB || fileURLToPath(new URL("healthtrack.db", import.meta.url));
export const SESSION_DAYS = 7;

const SCHEMA = `
CREATE TABLE IF NOT EXISTS patients (
    patient_id    TEXT PRIMARY KEY COLLATE NOCASE CHECK (length(trim(patient_id)) > 0),
    password_hash TEXT NOT NULL,
    share_token   TEXT UNIQUE
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS symptom_logs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id  TEXT    NOT NULL CHECK (length(trim(patient_id)) > 0),
    description TEXT    NOT NULL CHECK (length(trim(description)) > 0 AND length(description) <= 500),
    severity    INTEGER NOT NULL CHECK (typeof(severity) = 'integer' AND severity BETWEEN 1 AND 10),
    logged_at   TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS healthy_days (
    patient_id TEXT NOT NULL,
    day        TEXT NOT NULL,
    PRIMARY KEY (patient_id, day)
);
CREATE INDEX IF NOT EXISTS idx_symptom_logs_patient_time ON symptom_logs (patient_id, logged_at);
`;

export function connect(path) {
  const db = new DatabaseSync(path);
  db.exec("PRAGMA busy_timeout = 5000"); // the dashboard and sample script may be using the same file
  db.function("symptom_name", { deterministic: true }, symptomName);
  db.exec(SCHEMA);
  return db;
}

// Fixed-width UTC text, so sorting as text sorts by time.
const timestamp = (date) => date.toISOString().replace("Z", "000+00:00");
const sessionCutoff = () => timestamp(new Date(Date.now() - SESSION_DAYS * 24 * 60 * 60 * 1000));

export function validateEntry(description, severity, loggedAt) {
  const errors = {};
  if (typeof description !== "string") errors.description = "Description is required and must be text.";
  else if (!description.trim()) errors.description = "Description must not be empty.";
  else if ([...description.trim()].length > 500) errors.description = "Description must be 500 characters or fewer.";

  if (!Number.isInteger(severity)) errors.severity = "Severity is required and must be a whole number from 1 to 10.";
  else if (severity < 1 || severity > 10) errors.severity = "Severity must be between 1 and 10.";

  if (loggedAt) {
    if (loggedAt > new Date()) errors.logged_at = "Date and time must not be in the future.";
    else if (loggedAt < dayStart(isoDay(new Date()), -DAYS)) errors.logged_at = `Date must be within the past ${DAYS} days.`;
  }
  return errors;
}

export function addLog(db, patientId, description, severity, loggedAt = new Date()) {
  return db.prepare("INSERT INTO symptom_logs (patient_id, description, severity, logged_at) VALUES (?, ?, ?, ?) "
    + "RETURNING id, patient_id, description, severity, logged_at").get(patientId, description, severity, timestamp(loggedAt));
}

export function getLogs(db, patientId) {
  return db.prepare("SELECT id, patient_id, description, severity, logged_at FROM symptom_logs "
    + "WHERE patient_id = ? ORDER BY logged_at, id").all(patientId);
}

export function severityTrend(db, patientId, { days = DAYS, symptom = null, bySymptom = false } = {}) {
  const [column, group] = bySymptom ? ["symptom_name(description) AS symptom, ", "symptom, day"] : ["", "day"];
  return db.prepare(
    `SELECT ${column}date(logged_at, 'localtime') AS day, ROUND(AVG(severity), 2) AS avg_severity, COUNT(*) AS entries `
    + "FROM symptom_logs WHERE patient_id = :patientId AND date(logged_at, 'localtime') >= :firstDay "
    + `AND (:symptom IS NULL OR symptom_name(description) = :symptom) GROUP BY ${group} ORDER BY ${group}`,
  ).all({ patientId, firstDay: addDays(isoDay(new Date()), -days), symptom: symptom && symptomName(symptom) });
}

export function addHealthyDay(db, patientId, day) {
  db.prepare("INSERT OR IGNORE INTO healthy_days (patient_id, day) VALUES (?, ?)").run(patientId, day);
}

export function getHealthyDays(db, patientId) {
  return db.prepare("SELECT day FROM healthy_days WHERE patient_id = ? "
    + "EXCEPT SELECT date(logged_at, 'localtime') FROM symptom_logs WHERE patient_id = ? ORDER BY day")
    .all(patientId, patientId).map((row) => row.day);
}

export function history(db, patientId) {
  const logs = getLogs(db, patientId);
  return { patient_id: patientId, count: logs.length, logs, healthy_days: getHealthyDays(db, patientId) };
}

export const listPatients = (db) => db.prepare("SELECT patient_id FROM patients ORDER BY patient_id").all().map((row) => row.patient_id);

export function createPatient(db, patientId, passwordHash) {
  db.prepare("INSERT INTO patients (patient_id, password_hash) VALUES (?, ?)").run(patientId, passwordHash);
}

export const getPatient = (db, patientId) => db.prepare("SELECT * FROM patients WHERE patient_id = ?").get(patientId);

export function setShareToken(db, patientId, token) {
  db.prepare("UPDATE patients SET share_token = ? WHERE patient_id = ?").run(token, patientId);
}

export const patientForToken = (db, token) => db.prepare("SELECT patient_id FROM patients WHERE share_token = ?").get(token)?.patient_id;

const tokenHash = (token) => createHash("sha256").update(token).digest("hex");

export function createSession(db, patientId) {
  const token = randomBytes(32).toString("base64url");
  db.prepare("DELETE FROM sessions WHERE created_at <= ?").run(sessionCutoff());
  db.prepare("INSERT INTO sessions (token_hash, patient_id, created_at) VALUES (?, ?, ?)")
    .run(tokenHash(token), patientId, timestamp(new Date()));
  return token;
}

export const sessionPatient = (db, token) => db.prepare("SELECT patient_id FROM sessions WHERE token_hash = ? AND created_at > ?")
  .get(tokenHash(token), sessionCutoff())?.patient_id;

export function deleteSession(db, token) {
  db.prepare("DELETE FROM sessions WHERE token_hash = ?").run(tokenHash(token));
}

const slowHash = (password, salt) => promisify(scrypt)(password, salt, 64, { N: 2 ** 15, r: 8, p: 1, maxmem: 64 * 1024 * 1024 });

export async function hashPassword(password) {
  const salt = randomBytes(16);
  return `${salt.toString("hex")}$${(await slowHash(password, salt)).toString("hex")}`;
}

export async function checkPassword(stored, password) {
  const [salt, digest] = stored.split("$").map((part) => Buffer.from(part, "hex"));
  return timingSafeEqual(await slowHash(password, salt), digest);
}
