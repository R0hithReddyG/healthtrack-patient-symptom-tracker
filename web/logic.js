// Rules and calculations with no page or database code, so the server, both pages and the tests share them.

export const DAYS = 30;
export const ALL = "All symptoms";
export const AVERAGE = "Average of all symptoms";
export const COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
export const SHAPES = ["circle", "square", "triangle-up", "diamond", "triangle-down", "cross", "triangle-right", "triangle-left"];
export const SEVERITY_COLORS = ["#ffe58f", "#ffd866", "#ffc94a", "#ffb63d", "#ff9f3f", "#fb8547", "#d03f2a", "#c12d42", "#a32047", "#821543"];
const HEALTHY = "#218349", EMPTY = "#e1f2fb", INK = "#17324d";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const two = (n) => String(n).padStart(2, "0");

export const textColor = (severity) => (severity >= 7 ? "#ffffff" : INK);

export function symptomName(description) {
  const text = description.trim();
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();
}

// Days are "YYYY-MM-DD" strings in local time, so they compare and sort as text.
export const isoDay = (date) => `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;

export function dayStart(day, plusDays = 0) {
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date + plusDays);
}

export const addDays = (day, count) => isoDay(dayStart(day, count));
export const shortDay = (date) => `${two(date.getDate())} ${MONTHS[date.getMonth()]}`;
export const formatWhen = (date) => `${shortDay(date)} ${date.getFullYear()}, ${two(date.getHours())}:${two(date.getMinutes())}`;

export function symptomStyles(logs) {
  const names = [...new Set(logs.map((log) => symptomName(log.description)))];
  const styles = new Map(names.map((name, i) => [name, { color: COLORS[i % 8], shape: SHAPES[(i + Math.floor(i / 8)) % 8] }]));
  return styles.set(AVERAGE, { color: "#191919", shape: "circle" });
}

export function symptomFrequency(logs) {
  const groups = Map.groupBy(logs, (log) => symptomName(log.description));
  return [...groups].map(([symptom, entries]) => ({
    symptom,
    times: entries.length,
    avg: average(entries),
    worst: Math.max(...entries.map((log) => log.severity)),
    last: entries.map((log) => log.logged_at).sort().at(-1),
  })).sort((a, b) => b.times - a.times || b.avg - a.avg);
}

export const average = (logs) => logs.reduce((sum, log) => sum + log.severity, 0) / logs.length;

export function calendarDays(logs, healthyDays, today) {
  const byDay = Map.groupBy(logs, (log) => isoDay(new Date(log.logged_at)));
  return Array.from({ length: DAYS + 1 }, (_, i) => {
    const day = addDays(today, i - DAYS), date = dayStart(day), entries = byDay.get(day);
    const label = i === 0 || date.getDate() === 1 ? `${date.getDate()} ${MONTHS[date.getMonth()]}` : `${date.getDate()}`;
    const cell = { day, label, weekday: (date.getDay() + 6) % 7, fill: EMPTY, ink: INK, mark: "", note: "Nothing logged" };
    if (entries) {
      const worst = Math.max(...entries.map((log) => log.severity));
      return { ...cell, fill: SEVERITY_COLORS[worst - 1], ink: textColor(worst), mark: `${worst}`,
        note: entries.map((log) => `${log.description.slice(0, 40)} ${log.severity}`).join(", ") };
    }
    return healthyDays.includes(day) ? { ...cell, fill: HEALTHY, ink: "#ffffff", mark: "♥", note: "Healthy day" } : cell;
  });
}

// Average of the 7 days ending on `end`, and how it changed from the 7 days before.
export function lastWeek(logs, end) {
  const between = (from, to) => logs.filter(({ logged_at }) => {
    const when = new Date(logged_at);
    return when >= dayStart(end, from) && when < dayStart(end, to);
  });
  const last = between(-6, 1), previous = between(-13, -6);
  return {
    avg: last.length ? average(last) : null,
    change: last.length && previous.length ? average(last) - average(previous) : null,
  };
}

export function toCsv(logs) {
  const cell = (value) => {
    // A leading ' stops spreadsheets running a symptom description as a formula.
    const text = String(value).replace(/^[=+\-@\t\r]/, "'$&");
    return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
  };
  const rows = logs.map((log) => {
    const when = new Date(log.logged_at);
    const time = [when.getHours(), when.getMinutes(), when.getSeconds()].map(two).join(":");
    return [`${isoDay(when)} ${time}`, log.description, log.severity];
  });
  return [["when", "description", "severity"], ...rows].map((row) => row.map(cell).join(",") + "\n").join("");
}
