// Destructive device operations never receive an undo action.
const safe = new Set([
  "collection",
  "selection",
  "record",
  "settings",
  "filters",
]);
export function notice(text, kind, revert, now = Date.now()) {
  const undo = safe.has(kind) && typeof revert === "function";
  return {
    text,
    expires: now + (undo ? 12000 : 4800),
    undo: undo ? revert : null,
  };
}
export async function reverse(message, now = Date.now()) {
  if (!message.undo || message.expires <= now)
    throw new Error("Undo is no longer available.");
  const fn = message.undo;
  message.undo = null;
  await fn();
}
export function tell(...args) {
  window.dispatchEvent(
    new CustomEvent("phonesync-notice", { detail: notice(...args) }),
  );
}
export function post(data = {}) {
  return {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  };
}
