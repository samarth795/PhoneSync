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
export function useThumbnail(url) {
  const ref = useRef(null),
    [src, set] = useState();
  useEffect(() => {
    let release;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) release ??= subscribe(url, set);
      else if (release) {
        release();
        release = null;
        set(undefined);
      }
    });
    observer.observe(ref.current);
    return () => {
      observer.disconnect();
      release?.();
    };
  }, [url]);
  return [ref, src];
}
