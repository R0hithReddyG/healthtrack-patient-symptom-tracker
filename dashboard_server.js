import * as store from "./healthtrack.js";
import { HttpError, serve } from "./http.js";

const FILES = {
  "/": "dashboard.html", "/dashboard.js": "dashboard.js", "/api.js": "api.js", "/charts.js": "charts.js", "/dom.js": "dom.js",
  "/logic.js": "logic.js", "/style.css": "style.css", "/heart.svg": "heart.svg",
};

// No login here, so only this computer may use it. Checking the name in the address
// also stops a website that points its own domain at 127.0.0.1 from reading the data.
function localOnly(req) {
  if (!/^(127\.0\.0\.1|localhost)(:\d+)?$/.test(req.headers.host ?? "")) throw new HttpError(403, "The dashboard only works on this computer.");
}

export function createDashboard(db) {
  return serve([
    ["GET", /^\/api\/patients$/, () => [200, { patients: store.listPatients(db) }]],
    ["GET", /^\/api\/patients\/([^/]+)\/symptoms$/, ({ params }) => [200, store.history(db, params[0])]],
    ["GET", /^\/api\/patients\/([^/]+)\/severity-trend$/, ({ params, query }) =>
      [200, { trend: store.severityTrend(db, params[0], { symptom: query.get("symptom"), bySymptom: query.get("by_symptom") === "true" }) }]],
  ], FILES, localOnly);
}

if (process.argv[1] === import.meta.filename) {
  const port = process.env.DASHBOARD_PORT || 8502;
  createDashboard(store.connect(store.DB_PATH)).listen(port, "127.0.0.1", () => console.log(`Dashboard is running at http://127.0.0.1:${port}`));
}
