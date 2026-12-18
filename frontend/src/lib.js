export async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const error = data?.error;
    throw new Error(
      error ? `${error.message}${error.action ? ` ${error.action}` : ""}` : `Request failed (${res.status})`,
    );
  }
  return data;
}

export const thumbUrl = (deviceId, itemId, size = 400) =>
  `/api/devices/${encodeURIComponent(deviceId)}/photos/${itemId}/thumbnail?size=${size}`;

export const previewUrl = (deviceId, itemId) =>
  `/api/devices/${encodeURIComponent(deviceId)}/photos/${itemId}/preview`;

export function formatBytes(bytes) {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const i = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  return `${(bytes / 1024 ** i).toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

export function formatDate(iso) {
  if (!iso) return "Unknown date";
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function startOfDay(d) {
  const copy = new Date(d);
  copy.setHours(0, 0, 0, 0);
  return copy;
}

export function groupLabel(iso) {
  if (!iso) return "Unknown date";
  const date = new Date(iso);
  const today = startOfDay(new Date());
  const day = startOfDay(date);
  const diffDays = Math.round((today - day) / 86400000);
  if (diffDays === 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) {
    return date.toLocaleDateString(undefined, { weekday: "long" });
  }
  return date.toLocaleDateString(undefined, { month: "long", year: "numeric" });
}

/** Group newest-first items into [{ label, items }] preserving order. */
export function groupByDate(items) {
  const groups = [];
  let current = null;
  for (const item of items) {
    const label = groupLabel(item.modified_at);
    if (!current || current.label !== label) {
      current = { label, items: [] };
      groups.push(current);
    }
    current.items.push(item);
  }
  return groups;
}
