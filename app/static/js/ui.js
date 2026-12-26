// Small helpers shared by the dashboard. Text is set, never parsed as HTML.

export function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function button(text, onClick, className = "") {
  const node = element("button", className, text);
  node.type = "button";
  node.addEventListener("click", onClick);
  return node;
}

const IST = "Asia/Kolkata";

export function istTime(iso) {
  return new Date(iso).toLocaleTimeString("en-IN", {
    timeZone: IST, hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

export function dayText(iso) {
  return new Date(`${iso}T00:00:00+05:30`).toLocaleDateString("en-IN", {
    timeZone: IST, day: "numeric", month: "short", year: "numeric",
  });
}

export const dateTime = (iso) => `${new Date(iso).toLocaleDateString("en-IN", {
  timeZone: IST, day: "numeric", month: "short", year: "numeric",
})}, ${istTime(iso)}`;

// YYYY-MM-DD in India, the form a date input and the API use.
export const isoDay = (moment) => new Date(moment).toLocaleDateString("en-CA", { timeZone: IST });

// A ruled receipt: rows are [name, value, optional class].
export function slip(title, rows) {
  const box = element("div", "slip");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", title);
  box.append(element("h3", "", title));
  const details = element("dl");
  for (const [name, value, className] of rows) {
    const row = element("div", className || "");
    row.append(element("dt", "", name), element("dd", "", value));
    details.append(row);
  }
  box.append(details);
  return box;
}

// One status line per panel. kind is "", "loading", "success" or "error".
export function setStatus(node, kind, text) {
  node.className = `status ${kind}`.trim();
  node.textContent = text;
}

export function errorText(error) {
  const trace = error.traceId ? ` Trace ID: ${error.traceId}` : "";
  return `${error.message} (${error.code || "ERROR"})${trace}`;
}
