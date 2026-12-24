import { request } from "./api.js";
import { entryChart, monthCalendar, trendSection } from "./charts.js";
import { h, message, table } from "./dom.js";
import { ALL, AVERAGE, average, dayStart, formatWhen, isoDay, lastWeek, shortDay, symptomFrequency, symptomName, symptomStyles, toCsv } from "./logic.js";

const main = document.getElementById("report"), sidebar = document.getElementById("filters");
const longDay = (day) => `${shortDay(dayStart(day))} ${day.slice(0, 4)}`;
const metric = (label, value, note) => h("div", { class: "card metric" }, h("span", {}, label), h("strong", {}, value), note);

function changeNote(change) {
  if (change === null) return null;
  const rounded = change.toFixed(1), worse = Number(rounded) > 0, better = Number(rounded) < 0;
  return h("span", { class: worse ? "worse" : better ? "better" : "" }, worse ? `▲ +${rounded} (worse than the week before)`
    : better ? `▼ ${rounded} (better than the week before)` : "Same as the week before");
}

function downloadCsv(patientId, logs) {
  const url = URL.createObjectURL(new Blob([toCsv(logs)], { type: "text/csv" }));
  h("a", { href: url, download: `${patientId}_symptoms.csv` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function showPatient(patientId, dates) {
  const path = `/api/patients/${encodeURIComponent(patientId)}`;
  dates.replaceChildren();
  const report = h("div");
  main.replaceChildren(report);
  const { data, error } = await request("GET", `${path}/symptoms`);
  if (!report.isConnected) return; // another patient was picked while this one was loading
  if (error) return report.append(message("error", error));
  const { logs, healthy_days: healthyDays } = data;
  if (!logs.length) return report.append(message("info", `Patient ${patientId} hasn't logged any symptoms yet.`));

  const dayOf = (log) => isoDay(new Date(log.logged_at));
  const first = dayOf(logs[0]), last = dayOf(logs.at(-1)), styles = symptomStyles(logs);
  const dateBox = (value) => h("input", { type: "date", value, min: first, max: last, required: true, onchange: update });
  const start = dateBox(first), end = dateBox(last);
  dates.replaceChildren(h("label", {}, "From", start), h("label", {}, "To", end));

  const summary = h("div"), entries = h("section"), details = h("div");
  let choice = ALL;

  function update() {
    const from = start.value, to = end.value;
    const inRange = logs.filter((log) => dayOf(log) >= from && dayOf(log) <= to);
    entries.replaceChildren();
    details.replaceChildren();
    if (!from || !to || !inRange.length) return summary.replaceChildren(message("info", "No entries in this date range."));

    const week = lastWeek(inRange, to);
    summary.replaceChildren(
      h("p", { class: "caption" }, "Patient ", h("b", {}, patientId), `, ${longDay(from)} to ${longDay(to)}`),
      h("div", { class: "metrics" },
        metric("Entries", `${inRange.length}`),
        metric("Average severity", `${average(inRange).toFixed(1)} / 10`),
        metric("Worst severity", `${Math.max(...inRange.map((log) => log.severity))} / 10`),
        metric(`Average, 7 days to ${longDay(to)}`, week.avg === null ? "No entries" : `${week.avg.toFixed(1)} / 10`, changeNote(week.change))));

    const symptom = choice === ALL || choice === AVERAGE ? null : choice;
    const chosen = symptom ? inRange.filter((log) => symptomName(log.description) === symptom) : inRange;
    entries.replaceChildren(h("h2", {}, `${symptom ?? ALL}: every entry in the sidebar's date range`),
      chosen.length ? entryChart(chosen, styles, symptomName, from, to, `Line chart of symptom severity over time for patient ${patientId}`)
        : message("info", `No entries for ${symptom} in this date range.`));

    const newestFirst = inRange.toReversed();
    details.replaceChildren(
      h("h2", {}, "Symptoms by frequency"),
      table(["Symptom", "Times logged", "Avg severity", "Worst", "Last logged"],
        symptomFrequency(inRange).map((row) => [row.symptom, `${row.times}`, row.avg.toFixed(1), `${row.worst}`, formatWhen(new Date(row.last))])),
      h("h2", {}, "All entries"),
      table(["When", "Symptom", "Severity"], newestFirst.map((log) => [formatWhen(new Date(log.logged_at)), log.description, `${log.severity}`])),
      h("button", { onclick: () => downloadCsv(patientId, newestFirst) }, "Download CSV"));
  }

  const trend = trendSection(logs, (query) => request("GET", `${path}/severity-trend${query}`), (picked) => {
    choice = picked;
    update();
  });
  report.append(summary, monthCalendar(logs, healthyDays), trend,
    h("p", { class: "caption" }, "One point per day: the average severity of that day's entries. Uses the time range buttons above, not the date range in the sidebar."),
    entries, details);
}

const { data, error } = await request("GET", "/api/patients");
if (error) main.append(message("error", error));
else if (!data.patients.length) main.append(message("info", "No patients yet. Register and log symptoms in the HealthTrack patient app first."));
else {
  const dates = h("div");
  const select = h("select", { onchange: () => showPatient(select.value, dates) }, data.patients.map((id) => h("option", { value: id }, id)));
  sidebar.append(h("label", {}, "Patient", select), dates);
  showPatient(select.value, dates);
}
