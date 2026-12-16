import * as store from "./healthtrack.js";
import { DAYS, addDays, dayStart, isoDay } from "./web/logic.js";

const PATIENT_ID = "test", PASSWORD = "test1234";
const USUAL_SEVERITY = { Headache: 5, Tiredness: 4, "Body ache": 4, Nausea: 6, Dizziness: 3 };

const randomInt = (min, max) => min + Math.floor(Math.random() * (max - min + 1));

function randomSymptoms(coldDay) {
  if (coldDay >= 0 && coldDay < 6) return { Fever: 9 - coldDay, Cough: 8 - coldDay, "Sore throat": 7 - coldDay };
  if (Math.random() < 0.5) return {};
  const names = Object.keys(USUAL_SEVERITY).sort(() => Math.random() - 0.5).slice(0, Math.random() < 1 / 3 ? 2 : 1);
  return Object.fromEntries(names.map((name) => [name, USUAL_SEVERITY[name]]));
}

export async function loadSample(db) {
  const patient = store.getPatient(db, PATIENT_ID);
  if (patient && !await store.checkPassword(patient.password_hash, PASSWORD)) {
    throw new Error(`The patient ID "${PATIENT_ID}" belongs to someone else, so nothing was changed.`);
  }
  const hash = patient ? null : await store.hashPassword(PASSWORD);
  const coldStarted = randomInt(9, 24), today = isoDay(new Date());
  db.exec("BEGIN IMMEDIATE");
  try {
    if (hash) store.createPatient(db, PATIENT_ID, hash);
    db.prepare("DELETE FROM symptom_logs WHERE patient_id = ?").run(PATIENT_ID);
    db.prepare("DELETE FROM healthy_days WHERE patient_id = ?").run(PATIENT_ID);
    for (let daysAgo = DAYS; daysAgo > 0; daysAgo--) {
      const day = addDays(today, -daysAgo), symptoms = Object.entries(randomSymptoms(coldStarted - daysAgo));
      for (const [name, severity] of symptoms) {
        const when = dayStart(day);
        when.setHours(randomInt(8, 21), randomInt(0, 59));
        store.addLog(db, PATIENT_ID, name, severity + randomInt(-1, 1), when);
      }
      if (!symptoms.length && Math.random() < 0.85) store.addHealthyDay(db, PATIENT_ID, day);
    }
    db.exec("COMMIT");
  } catch (error) {
    db.exec("ROLLBACK");
    throw error;
  }
}

if (process.argv[1] === import.meta.filename) {
  const db = store.connect(store.DB_PATH);
  try {
    await loadSample(db);
    console.log(`Sample profile ready. Patient ID: ${PATIENT_ID}  Password: ${PASSWORD}`);
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  } finally {
    db.close();
  }
}
