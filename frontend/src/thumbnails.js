import { useEffect, useRef, useState } from "react";

// Only visible tile subscriptions own a request or an object URL.
const jobs = new Map(),
  pending = new Set();
let active = 0;
function pump() {
  while (active < 4 && pending.size) {
    const [job] = pending;
    pending.delete(job);
    active++;
    run(job).finally(() => {
      active--;
      pump();
    });
  }
}
async function run(job) {
  const signal = job.controller.signal;
  for (let attempt = 0; attempt < 3 && !signal.aborted; attempt++) {
    try {
      const res = await fetch(job.url, { signal, cache: "no-store" });
      if (res.ok) {
        const blob = await res.blob();
        if (!signal.aborted) job.src = URL.createObjectURL(blob);
        break;
      }
      if (res.status < 500 && res.status !== 429) break;
    } catch {
      if (signal.aborted) return;
    }
    if (attempt < 2)
      await new Promise((r) => setTimeout(r, 180 * 2 ** attempt));
  }
  job.src ??= false;
  job.listeners.forEach((set) => set(job.src));
}
function subscribe(url, set) {
  let job = jobs.get(url);
  if (!job) {
    job = { url, controller: new AbortController(), listeners: new Set() };
    jobs.set(url, job);
    pending.add(job);
  }
  job.listeners.add(set);
  set(job.src);
  pump();
  return () => {
    job.listeners.delete(set);
    if (!job.listeners.size) {
      pending.delete(job);
      jobs.delete(url);
      job.controller.abort();
      if (job.src) URL.revokeObjectURL(job.src);
    }
  };
}
const tiles = new WeakMap();
let observer;
export function useThumbnail(url) {
  const ref = useRef(null),
    [src, set] = useState();
  useEffect(() => {
    const tile = ref.current;
    let release, timer;
    set(undefined);
    observer ??= new IntersectionObserver((entries) => {
      for (const entry of entries)
        tiles.get(entry.target)?.(entry.isIntersecting);
    });
    tiles.set(tile, (visible) => {
      clearTimeout(timer);
      if (visible)
        timer = setTimeout(() => {
          release ??= subscribe(url, set);
        }, 55);
      else {
        release?.();
        release = undefined;
        set(undefined);
      }
    });
    observer.observe(tile);
    return () => {
      clearTimeout(timer);
      observer.unobserve(tile);
      tiles.delete(tile);
      release?.();
    };
  }, [url]);
  return [ref, src];
}
