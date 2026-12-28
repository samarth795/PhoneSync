import { useEffect, useRef, useState } from "react";

export async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const error = data?.error;
    throw new Error(
      error
        ? `${error.message}${error.action ? ` ${error.action}` : ""}`
        : `Request failed (${res.status})`,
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
  const i = Math.min(
    Math.floor(Math.log(bytes) / Math.log(1024)),
    units.length - 1,
  );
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

const weekday = new Intl.DateTimeFormat(undefined, { weekday: "long" });
const monthYear = new Intl.DateTimeFormat(undefined, {
  month: "long",
  year: "numeric",
});
export function groupLabel(iso) {
  if (!iso) return "Unknown date";
  const date = new Date(iso);
  const today = startOfDay(new Date());
  const day = startOfDay(date);
  const diffDays = Math.round((today - day) / 86400000);
  if (diffDays === 0) return "Today";
  if (diffDays === 1) return "Yesterday";
  if (diffDays < 7) {
    return weekday.format(date);
  }
  return monthYear.format(date);
}

/** Group newest-first items into [{ label, items }] preserving order. */
export function groupByDate(items) {
  const labels = new Map();
  const groups = [];
  let current = null;
  for (const item of items) {
    const key = startOfDay(new Date(item.modified_at || 0)).getTime();
    if (!labels.has(key)) labels.set(key, groupLabel(item.modified_at));
    const label = labels.get(key);
    if (!current || current.label !== label) {
      current = { label, items: [] };
      groups.push(current);
    }
    current.items.push(item);
  }
  return groups;
}

/* ---- Filename template ---- */

export const TEMPLATE_KEY = "phonesync-filename-template";
export const DEFAULT_TEMPLATE = "{original}";
export const TEMPLATE_TOKENS = [
  ["{original}", "Original name"],
  ["{date}", "Date taken"],
  ["{time}", "Time taken"],
  ["{index}", "Number in batch"],
];

export function loadTemplate() {
  try {
    return localStorage.getItem(TEMPLATE_KEY) || DEFAULT_TEMPLATE;
  } catch {
    return DEFAULT_TEMPLATE;
  }
}

export function saveTemplate(value) {
  try {
    localStorage.setItem(TEMPLATE_KEY, value || DEFAULT_TEMPLATE);
  } catch {
    /* persistence is best-effort */
  }
}

const pad2 = (n) => String(n).padStart(2, "0");

/** Render a filename template for preview. Extension is handled separately. */
export function renderTemplate(
  template,
  { original = "IMG_1234", date = new Date(), index = 1 } = {},
) {
  const d = date instanceof Date ? date : new Date(date);
  const values = {
    "{original}": original,
    "{date}": `${d.getFullYear()}${pad2(d.getMonth() + 1)}${pad2(d.getDate())}`,
    "{time}": `${pad2(d.getHours())}${pad2(d.getMinutes())}${pad2(d.getSeconds())}`,
    "{index}": String(index),
  };
  const rendered = (template || DEFAULT_TEMPLATE)
    .replace(
      /\{(original|date|time|index)\}/g,
      (token) => values[token] ?? token,
    )
    .replace(/[\\/:*?"<>|]/g, "-")
    .trim();
  return rendered || original;
}

/* ---- Clipboard (LAN pages are not secure contexts, so fallback matters) ---- */

export async function copyText(text) {
  if (!text) return false;
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
    throw new Error("Clipboard API unavailable");
  } catch {
    try {
      const area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      area.setSelectionRange(0, text.length);
      const ok = document.execCommand("copy");
      area.remove();
      return ok;
    } catch {
      return false;
    }
  }
}

/* ---- Transfer speed / ETA (rolling window over bytes done) ---- */

export function formatRate(bytesPerSecond) {
  if (!bytesPerSecond || bytesPerSecond <= 0) return null;
  const mb = bytesPerSecond / (1024 * 1024);
  if (mb >= 0.1) return `${mb.toFixed(mb >= 10 ? 1 : 2)} MB/s`;
  return `${Math.max(1, Math.round(bytesPerSecond / 1024))} KB/s`;
}

export function formatEta(seconds) {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds))
    return null;
  if (seconds < 1) return "almost done";
  const total = Math.ceil(seconds);
  if (total < 60) return `${total}s left`;
  if (total < 3600) {
    return `${Math.floor(total / 60)}m ${pad2(total % 60)}s left`;
  }
  return `${Math.floor(seconds / 3600)}h ${pad2(Math.floor((seconds % 3600) / 60))}m left`;
}

/**
 * Rolling transfer rate from a bytes-done counter that updates over time.
 * Samples older than ~6s are dropped so the rate tracks current speed,
 * not the average since the start. Resets when the counter goes backwards
 * (a new transfer) or when `active` turns off.
 */
export function useTransferRate(bytesDone, bytesTotal, active) {
  const samplesRef = useRef([]);
  const [rate, setRate] = useState(0);

  useEffect(() => {
    if (!active) {
      samplesRef.current = [];
      setRate(0);
      return;
    }
    const now = Date.now();
    const samples = samplesRef.current;
    if (samples.length && bytesDone < samples[samples.length - 1].bytes) {
      samplesRef.current = [];
    }
    const list = samplesRef.current;
    if (!list.length || list[list.length - 1].bytes !== bytesDone) {
      list.push({ t: now, bytes: bytesDone });
    }
    while (list.length > 2 && now - list[0].t > 6000) list.shift();
    if (list.length >= 2) {
      const first = list[0];
      const last = list[list.length - 1];
      const dt = (last.t - first.t) / 1000;
      if (dt >= 0.4 && last.bytes > first.bytes) {
        setRate((last.bytes - first.bytes) / dt);
      }
    }
    // If the counter stalls, the last rate stops being true — clear it.
    const decay = setTimeout(() => setRate(0), 6500);
    return () => clearTimeout(decay);
  }, [bytesDone, active]);

  const remaining =
    bytesTotal && bytesTotal > bytesDone ? bytesTotal - bytesDone : 0;
  const etaSeconds = rate > 0 && remaining > 0 ? remaining / rate : null;
  return {
    rate,
    rateLabel: formatRate(rate),
    etaSeconds,
    etaLabel: formatEta(etaSeconds),
  };
}

/* ---- Share / clipboard payloads (tolerant of shape variations) ---- */

export function normalizeShareFiles(data) {
  const list = Array.isArray(data)
    ? data
    : data?.files || data?.items || data?.shared || [];
  if (!Array.isArray(list)) return [];
  return list
    .map((file) => ({
      id: file.id ?? file.file_id ?? file.name ?? file.filename,
      name: file.name || file.filename || "Shared file",
      type: file.content_type || "File",
      size: file.size ?? file.size_bytes ?? file.bytes ?? null,
      url: file.url || file.download_url || null,
    }))
    .filter((file) => file.id !== undefined && file.id !== null);
}

/** Returns [{ text, from_phone, at }] oldest-first when the backend orders so. */
export function normalizeTextEntries(data) {
  if (!data) return [];
  const asEntry = (entry, fromPhone) => {
    if (!entry) return null;
    if (typeof entry === "string")
      return { text: entry, from_phone: fromPhone, at: null };
    const text = entry.text ?? entry.message ?? entry.content;
    if (!text) return null;
    return {
      text,
      from_phone:
        entry.from_phone ?? (entry.from ? entry.from === "phone" : fromPhone),
      at: entry.at || entry.created_at || entry.updated_at || null,
    };
  };
  const list = Array.isArray(data)
    ? data
    : data.texts || data.messages || data.items || data.entries;
  if (Array.isArray(list)) return list.map((e) => asEntry(e)).filter(Boolean);
  const entries = [];
  const single = asEntry(data, data.from_phone);
  if (single) entries.push(single);
  for (const [key, fromPhone] of [
    ["phone", true],
    ["desktop", false],
    ["from_phone_text", true],
    ["latest_from_phone", true],
    ["from_computer_text", false],
    ["latest_from_computer", false],
  ]) {
    const entry = asEntry(data[key], fromPhone);
    if (
      entry &&
      !entries.some((e) => e.text === entry.text && e.from_phone === fromPhone)
    ) {
      entries.push(entry);
    }
  }
  if (typeof data.from_phone === "string") {
    entries.push({ text: data.from_phone, from_phone: true, at: null });
  }
  if (typeof data.from_computer === "string") {
    entries.push({ text: data.from_computer, from_phone: false, at: null });
  }
  return entries;
}

export function latestTextFrom(entries, fromPhone) {
  const matching = entries.filter((e) => Boolean(e.from_phone) === fromPhone);
  if (!matching.length) return null;
  const stamped = matching.filter(
    (e) => e.at && !Number.isNaN(Date.parse(e.at)),
  );
  if (stamped.length) {
    return stamped.reduce((a, b) =>
      Date.parse(b.at) >= Date.parse(a.at) ? b : a,
    );
  }
  return matching[matching.length - 1];
}
