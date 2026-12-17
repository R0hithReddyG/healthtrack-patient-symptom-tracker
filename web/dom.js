function fill(element, props, children) {
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "style") for (const [property, setting] of Object.entries(value)) element.style.setProperty(property, setting);
    else if (value === true) element.setAttribute(name, "");
    else if (value !== false && value != null) element.setAttribute(name, value);
  }
  // append() adds strings as plain text, so patient text can never run as HTML.
  element.append(...children.flat().filter((child) => child != null));
  return element;
}

export const h = (tag, props = {}, ...children) => fill(document.createElement(tag), props, children);
export const svg = (tag, props = {}, ...children) => fill(document.createElementNS("http://www.w3.org/2000/svg", tag), props, children);

export const message = (kind, text) => h("p", { class: `message ${kind}`, role: kind === "error" ? "alert" : "status" }, text);

export function table(headings, rows) {
  return h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, headings.map((heading) => h("th", { scope: "col" }, heading)))),
    h("tbody", {}, rows.map((cells) => h("tr", {}, cells.map((cell) => (cell instanceof Node ? cell : h("td", {}, cell))))))));
}

let radioGroups = 0;
export function radioPills(label, options, { selected, className = "", onchange, styleFor = () => ({}) } = {}) {
  const name = `radio-${radioGroups++}`;
  return h("fieldset", { class: `pills ${className}` }, h("legend", {}, label),
    options.map((option) => h("label", { class: "pill", style: styleFor(option) },
      h("input", { type: "radio", name, value: option, checked: option === selected, onchange: () => onchange?.(option) }), h("span", {}, String(option)))));
}
