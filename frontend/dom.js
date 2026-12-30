// Every value from the API is rendered as a text node.
export function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value !== null && value !== undefined) {
      node.setAttribute(key, value === true ? "" : String(value));
    }
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

export const button = (label, action, css = "secondary") =>
  el("button", { type: "button", class: css, onclick: action }, label);
export const panel = (title, ...contents) => el("section", { class: "panel" }, el("h2", {}, title), contents);
export const empty = text => el("p", { class: "empty" }, text);
export const json = value => el("pre", {}, JSON.stringify(value, null, 2));
export const value = item => item === null || item === undefined || item === "" ? "—" : item;
export const pairs = entries => el("dl", {}, entries.map(([label, item]) => [el("dt", {}, label), el("dd", {}, value(item))]));
export function badge(text) {
  const lowered = String(text || "").toLowerCase();
  const tone = ["resolved", "closed", "approved", "healthy", "success", "completed"].includes(lowered) ? "good"
    : ["escalated", "rejected", "failed", "expired", "error"].includes(lowered) ? "bad"
    : lowered.includes("awaiting") || lowered === "pending" ? "warn" : "";
  return el("span", { class: "badge " + tone }, value(text));
}
export const field = (label, control) => el("label", { class: "field" }, label, control);
export function select(name, options) {
  return el("select", { name }, options.map(([key, label]) => el("option", { value: key }, label)));
}
export function table(headers, rows) {
  return el("div", { class: "table-wrap", tabindex: "0", role: "region", "aria-label": headers.join(", ") },
    el("table", {}, el("thead", {}, el("tr", {}, headers.map(label => el("th", { scope: "col" }, label)))),
      el("tbody", {}, rows.map(row => el("tr", {}, row.map(cell => el("td", {}, cell)))))));
}
export function collapsible(label, ...children) {
  return el("details", {}, el("summary", {}, label), children);
}
