import { h, message, radioPills, svg, table } from "./dom.js";
import { ALL, AVERAGE, DAYS, addDays, calendarDays, dayStart, formatWhen, isoDay, shortDay, symptomFrequency, symptomStyles } from "./logic.js";

const RANGES = { "Past 7 days": 7, "Past 15 days": 15, "Past 30 days": DAYS, Custom: null };
const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAY_MS = 24 * 60 * 60 * 1000;
const MARKERS = {
  circle: "M5 0A5 5 0 1 1-5 0A5 5 0 1 1 5 0Z",
  square: "M-4.5-4.5H4.5V4.5H-4.5Z",
  diamond: "M0-6.5L5.5 0L0 6.5L-5.5 0Z",
  cross: "M-2-6H2V-2H6V2H2V6H-2V2H-6V-2H-2Z",
  "triangle-up": "M0-6L6 5H-6Z",
  "triangle-down": "M0 6L6-5H-6Z",
  "triangle-right": "M6 0L-5 6V-6Z",
  "triangle-left": "M-6 0L5 6V-6Z",
};

const marker = ({ color, shape }, x, y) => svg("path", { d: MARKERS[shape], fill: color, stroke: "#fff", "stroke-width": 1, transform: `translate(${x} ${y})` });

export function monthCalendar(logs, healthyDays) {
  const days = calendarDays(logs, healthyDays, isoDay(new Date()));
  return h("section", {},
    h("h2", {}, `The last ${DAYS} days`),
    h("div", { class: "calendar card" },
      h("div", { class: "week", "aria-hidden": "true" }, WEEKDAYS.map((name) => h("span", {}, name))),
      h("ol", { class: "week" }, days.map((day, i) => {
        const description = `${shortDay(dayStart(day.day))}: ${day.note}`;
        return h("li", { title: description, style: { background: day.fill, color: day.ink, ...(i === 0 && { "grid-column-start": day.weekday + 1 }) } },
          h("span", { class: "sr-only" }, description),
          h("small", { "aria-hidden": "true" }, day.label), h("b", { "aria-hidden": "true" }, day.mark));
      }))),
    h("p", { class: "caption" }, "The number is that day's worst severity. A heart is a healthy day. Pale days have nothing logged."));
}

/** points: [{ time, value, symptom, lines: [tooltip text] }], sorted by time. from and to are the edges of the chart in milliseconds. */
export function lineChart(points, styles, { from, to, yTitle, description }) {
  const shown = [...styles.keys()].filter((name) => points.some((point) => point.symptom === name));
  const plot = h("div", { class: "plot" });
  const tip = h("div", { class: "tooltip", hidden: true });
  const height = 340, left = 44, right = 16, top = 12, bottom = 30;

  function draw(width) {
    const x = (time) => left + ((time - from) / (to - from)) * (width - left - right);
    const y = (value) => top + (1 - value / 10) * (height - top - bottom);
    const picture = svg("svg", { width, height, role: "img", "aria-label": description });
    for (const value of [0, 2, 4, 6, 8, 10]) {
      picture.append(svg("line", { x1: left, x2: width - right, y1: y(value), y2: y(value), class: "grid" }),
        svg("text", { x: left - 8, y: y(value) + 4, "text-anchor": "end" }, String(value)));
    }
    picture.append(svg("text", { transform: `translate(12 ${(height - bottom) / 2}) rotate(-90)`, "text-anchor": "middle" }, yTitle));

    const lastDay = isoDay(new Date(to - 1));
    const every = Math.max(1, Math.ceil((to - from) / DAY_MS / ((width - left - right) / 64)));
    for (let day = isoDay(new Date(from + DAY_MS - 1)); day <= lastDay; day = addDays(day, every)) {
      picture.append(svg("text", { x: x(dayStart(day).getTime()), y: height - 8, "text-anchor": "middle" }, shortDay(dayStart(day))));
    }

    const guide = svg("line", { y1: top, y2: height - bottom, class: "guide", visibility: "hidden" });
    picture.append(guide);
    for (const name of shown) {
      const mine = points.filter((point) => point.symptom === name);
      picture.append(svg("polyline", { points: mine.map((point) => `${x(point.time)},${y(point.value)}`).join(" "), fill: "none", stroke: styles.get(name).color, "stroke-width": 2 }));
      picture.append(...mine.map((point) => marker(styles.get(name), x(point.time), y(point.value))));
    }

    const hide = () => {
      tip.hidden = true;
      guide.setAttribute("visibility", "hidden");
    };
    const show = (event) => {
      const mouse = event.clientX - picture.getBoundingClientRect().left;
      const nearest = points.reduce((best, point) => (Math.abs(x(point.time) - mouse) < Math.abs(x(best.time) - mouse) ? point : best));
      const at = x(nearest.time);
      guide.setAttribute("x1", at);
      guide.setAttribute("x2", at);
      guide.setAttribute("visibility", "visible");
      tip.replaceChildren(...points.filter((point) => point.time === nearest.time).map((point) => h("div", {}, h("b", {}, point.symptom), ...point.lines.map((line) => h("div", {}, line)))));
      tip.hidden = false;
      tip.style.left = `${Math.max(0, at + 12 + tip.offsetWidth > width ? at - 12 - tip.offsetWidth : at + 12)}px`;
    };
    picture.addEventListener("pointermove", show);
    picture.addEventListener("pointerdown", show);
    picture.addEventListener("pointerleave", hide);
    hide();
    plot.replaceChildren(picture, tip);
  }

  let drawnWidth;
  new ResizeObserver(([{ contentRect }]) => {
    const width = Math.floor(contentRect.width);
    if (width > 0 && width !== drawnWidth) draw(drawnWidth = width);
  }).observe(plot);
  return h("div", { class: "card" }, plot, shown.length > 1
    ? h("ul", { class: "legend" }, shown.map((name) => h("li", {}, svg("svg", { width: 14, height: 14, viewBox: "-7 -7 14 14", "aria-hidden": "true" }, marker(styles.get(name), 0, 0)), name)))
    : null);
}

/** Symptom drop-down, time range and chart. loadTrend(query) returns { data, error }. onChoice runs whenever the symptom changes. */
export function trendSection(logs, loadTrend, onChoice) {
  const heading = h("h2", {}, "Average severity per day");
  if (!logs.length) return h("section", {}, heading, message("info", "No entries yet, so there's nothing to chart."));

  const today = isoDay(new Date()), firstDay = addDays(today, -DAYS), styles = symptomStyles(logs);
  const chart = h("div");
  let choice, trend, error, range = "Past 30 days";

  const select = h("select", { onchange: choose }, [...symptomFrequency(logs).map((row) => row.symptom), ALL, AVERAGE].map((name) => h("option", {}, name)));
  const dateBox = (value) => h("input", { type: "date", value, min: firstDay, max: today, required: true, onchange: draw });
  const start = dateBox(firstDay), end = dateBox(today);
  const custom = h("div", { class: "row", hidden: true }, h("label", {}, "From", start), h("label", {}, "To", end));

  async function choose() {
    const mine = choice = select.value;
    trend = error = undefined; // never draw the last symptom's numbers under the new name
    onChoice?.(choice);
    const query = choice === ALL ? "?by_symptom=true" : choice === AVERAGE ? "" : `?symptom=${encodeURIComponent(choice)}`;
    const answer = await loadTrend(query);
    if (mine !== choice) return; // a newer choice was made while this one was loading
    ({ error } = answer);
    trend = answer.data?.trend;
    draw();
  }

  function draw() {
    if (error) return chart.replaceChildren(message("error", error));
    if (!trend) return;
    const [from, to] = range === "Custom" ? [start.value, end.value] : [addDays(today, -RANGES[range]), today];
    if (range === "Custom" && !(start.validity.valid && end.validity.valid)) {
      return chart.replaceChildren(message("error", `Pick dates within the past ${DAYS} days.`));
    }
    if (from > to) return chart.replaceChildren(message("error", "Pick a start date that isn't after the end date."));
    const rows = trend.filter((row) => row.day >= from && row.day <= to);
    const period = `${shortDay(dayStart(from))} to ${shortDay(dayStart(to))}`;
    if (!rows.length) {
      return chart.replaceChildren(message("info", `No entries for ${[ALL, AVERAGE].includes(choice) ? "any symptom" : choice} from ${period}.`));
    }
    const points = rows.map((row) => ({
      time: dayStart(row.day).getTime(), value: row.avg_severity, symptom: row.symptom ?? choice, entries: row.entries,
      lines: [shortDay(dayStart(row.day)), `Average severity ${row.avg_severity.toFixed(1)}`, `Entries that day: ${row.entries}`],
    })).sort((a, b) => a.time - b.time);
    chart.replaceChildren(lineChart(points, styles, {
      from: dayStart(from).getTime() - DAY_MS / 2, to: dayStart(to).getTime() + DAY_MS / 2,
      yTitle: "Average severity", description: `Line chart of average severity per day from ${period}: ${choice}`,
    }), h("details", {}, h("summary", {}, "Show as a table"),
      table(["Day", "Symptom", "Average severity", "Entries"], points.map((point) => [shortDay(new Date(point.time)), point.symptom, point.value.toFixed(1), `${point.entries}`]))));
  }

  const ranges = radioPills("Time range", Object.keys(RANGES), { selected: range, onchange: (picked) => {
    range = picked;
    custom.hidden = picked !== "Custom";
    draw();
  } });
  choose();
  return h("section", {}, heading, h("label", {}, "Symptom", select), ranges, custom, chart);
}

export function entryChart(logs, styles, nameOf, startDay, endDay, description) {
  const points = logs.map((log) => ({
    time: new Date(log.logged_at).getTime(), value: log.severity, symptom: nameOf(log.description),
    lines: [formatWhen(new Date(log.logged_at)), log.description, `Severity ${log.severity}`],
  }));
  return lineChart(points, styles, { from: dayStart(startDay).getTime(), to: dayStart(endDay, 1).getTime(), yTitle: "Severity", description });
}
