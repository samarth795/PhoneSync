export const bytes = (i) => i.size_bytes + (i.companion_size_bytes || 0);
export function day(i) {
  if (!i.modified_at) return "";
  const d = new Date(i.modified_at);
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
}
export function matches(i, f, info = {}) {
  const date = day(i),
    w = i.width || info.width,
    h = i.height || info.height;
  const mb = bytes(i) / 1e6;
  return (
    (!f.start || date >= f.start) &&
    (!f.end || (date && date <= f.end)) &&
    (!f.month || date.startsWith(f.month)) &&
    (!f.min || mb >= +f.min) &&
    (!f.max || mb <= +f.max) &&
    (!f.mp || w * h >= f.mp * 1e6) &&
    (!f.shape ||
      (w &&
        h &&
        (w === h ? "Square" : w > h ? "Landscape" : "Portrait") === f.shape)) &&
    (!f.camera ||
      [info.camera, info.lens, info.iso, info.aperture, info.focal_length]
        .join(" ")
        .toLowerCase()
        .includes(f.camera.toLowerCase()))
  );
}
export function candidates(items) {
  const buckets = new Map();
  for (const i of items) {
    if (!i.size_bytes) continue;
    const key = [i.kind, i.size_bytes, i.companion_size_bytes].join("/");
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(i);
  }
  return [...buckets.values()].filter((g) => g.length > 1);
}
export function read(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch {
    return fallback;
  }
}
export function write(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    alert("Browser storage full. Changes could not be saved.");
    return false;
  }
}
