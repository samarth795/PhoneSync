// Compare against a group's anchor to avoid chains of weak pairwise matches.
export function similar(a, b) {
  if (!a.usable || !b.usable || Math.abs(a.aspect - b.aspect) > 0.07)
    return false;
  if (a.color.some((x, i) => Math.abs(x - b.color[i]) > 24)) return false;
  let bits = BigInt("0x" + a.hash) ^ BigInt("0x" + b.hash),
    n = 0;
  while (bits) {
    if (++n > 7) return false;
    bits &= bits - 1n;
  }
  return true;
}
export function suggestions(items, signals, mode) {
  const groups = [];
  const ordered = items
    .filter((i) => signals[i.id]?.usable)
    .sort((a, b) => Date.parse(b.modified_at) - Date.parse(a.modified_at));
  if (mode === "soft") {
    const candidates = ordered.filter((i) => signals[i.id].soft);
    return candidates.length ? [candidates] : [];
  }
  for (const item of ordered) {
    const time = Date.parse(item.modified_at);
    if (!Number.isFinite(time)) continue;
    let match = false;
    for (let j = groups.length - 1; j >= Math.max(0, groups.length - 48); j--) {
      const first = groups[j][0];
      if (Date.parse(first.modified_at) - time > 90000) break;
      if (similar(signals[first.id], signals[item.id])) {
        groups[j].push(item);
        match = true;
        break;
      }
    }
    if (!match) groups.push([item]);
  }
  return groups
    .filter((g) => g.length > 1)
    .map((g) =>
      g.sort((a, b) => signals[b.id].sharpness - signals[a.id].sharpness),
    );
}

// Same calendar date in different years. Prefer the closest local clock time.
export function timeTwins(items) {
  const dates = new Map(),
    pairs = [];
  for (const item of items) {
    if (!item.modified_at || item.kind === "video" || item.is_screenshot)
      continue;
    const d = new Date(item.modified_at),
      key = d.getMonth() * 32 + d.getDate(),
      minute = d.getHours() * 60 + d.getMinutes();
    if (!dates.has(key)) dates.set(key, []);
    dates.get(key).push({ year: d.getFullYear(), minute, item });
  }
  for (const bucket of dates.values()) {
    bucket.sort((a, b) => a.minute - b.minute);
    let best = null;
    for (let i = 1; i < bucket.length; i++) {
      const a = bucket[i - 1],
        b = bucket[i],
        gap = b.minute - a.minute;
      if (a.year !== b.year && (!best || gap < best.gap))
        best = { gap, items: [a.item, b.item] };
    }
    if (best) pairs.push(best);
  }
  return pairs.sort((a, b) => a.gap - b.gap);
}
