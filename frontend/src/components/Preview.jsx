import { Collections } from "./Library";
import { useRef, useCallback, useEffect, useState } from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Info,
  Loader2,
  MapPin,
  Sparkles,
  X,
} from "lucide-react";
import { api, formatBytes, formatDate, previewUrl } from "../lib.js";

export default function Preview({
  deviceId,
  items,
  index,
  onClose,
  onNavigate,
  onSend,
  onSave,
  books,
  change,
  imported,
  remember,
}) {
  const item = items[index];
  const [motion, play] = useState(false);
  const [slides, start] = useState(false);
  const [zoom, scale] = useState(1);
  const [position, move] = useState([0, 0]);
  const [organize, showBooks] = useState(false);
  const [active, setActive] = useState("Favourites");
  const drag = useRef(null);
  const [loaded, setLoaded] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [info, setInfo] = useState(null);
  const [copyState, setCopyState] = useState("idle"); // idle | copied | failed

  useEffect(() => {
    if (!showInfo || !item) return;
    setInfo(null);
    const c = new AbortController();
    api(`/api/devices/${encodeURIComponent(deviceId)}/photos/${item.id}/info`, {
      signal: c.signal,
    })
      .then((data) => {
        setInfo(data);
        remember(item.id, data);
      })
      .catch(() => {
        if (!c.signal.aborted) setInfo({});
      });
    return () => c.abort();
  }, [showInfo, deviceId, item?.id]);

  const prev = useCallback(
    () => onNavigate(Math.max(index - 1, 0)),
    [index, onNavigate],
  );
  const next = useCallback(
    () => onNavigate(Math.min(index + 1, items.length - 1)),
    [index, items.length, onNavigate],
  );

  useEffect(() => {
    setLoaded(false);
    scale(1);
    move([0, 0]);
    play(false);
    setCopyState("idle");
  }, [item?.id]);

  useEffect(() => {
    if (!slides) return;
    const timer = setTimeout(
      () => onNavigate((index + 1) % items.length),
      4500,
    );
    return () => clearTimeout(timer);
  }, [slides, index, items.length, onNavigate]);
  const copyPath = async (e) => {
    const path = e.shiftKey ? item.path : item.name;
    if (!path) return;
    try {
      if (!navigator.clipboard?.writeText)
        throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(path);
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    setTimeout(() => setCopyState("idle"), 2200);
  };

  useEffect(() => {
    const onKey = (e) => {
      if (/INPUT|SELECT|VIDEO/.test(e.target.tagName)) return;
      if (e.key.toLowerCase() === "p") start((s) => !s);
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft") prev();
      if (e.key === "ArrowRight") next();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, prev, next]);

  // Preload neighbours so arrow-key browsing feels instant.
  useEffect(() => {
    for (const neighbour of [items[index - 1], items[index + 1]]) {
      if (neighbour && neighbour.kind !== "video") {
        const img = new Image();
        img.src = previewUrl(deviceId, neighbour.id);
      }
    }
  }, [deviceId, items, index]);

  if (!item) return null;
  const totalSize = item.size_bytes + (item.companion_size_bytes || 0);

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`Preview ${item.name}`}
      className="fade-in fixed inset-0 z-50 flex flex-col bg-black/88 backdrop-blur-2xl"
      onClick={onClose}
    >
      <header
        className="glass-soft mx-4 mt-4 flex items-center gap-3 rounded-[24px] px-5 py-3.5 text-white"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2 truncate text-[15px] font-semibold">
            {item.name}
            {item.kind === "live_photo" && (
              <span className="flex shrink-0 items-center gap-1 rounded-full bg-white/15 px-2 py-0.5 text-[11px] font-semibold">
                <Sparkles size={11} /> Live Photo
              </span>
            )}
          </p>
          <p className="truncate text-[13px] text-white/60">
            {formatDate(item.modified_at)} · {formatBytes(totalSize)} ·{" "}
            {item.folder}
          </p>
        </div>
        <span className="shrink-0 text-[13px] font-medium text-white/60 tabular-nums">
          {(index + 1).toLocaleString()} of {items.length.toLocaleString()}
        </span>
        <button
          type="button"
          onClick={() => setShowInfo(!showInfo)}
          aria-label="Photo info"
          aria-pressed={showInfo}
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full transition focus-visible:ring-2 focus-visible:ring-white ${showInfo ? "bg-[#0a84ff] text-white" : "bg-white/12 text-white hover:bg-white/22"}`}
        >
          <Info size={17} />
        </button>
        <button
          type="button"
          onClick={copyPath}
          title={
            item.path
              ? `Copy filename · Shift for path: ${item.path}`
              : "Copy filename · Shift for path"
          }
          aria-label="Copy filename · Shift for path"
          className="flex shrink-0 items-center gap-1.5 rounded-full bg-white/12 px-3.5 py-2 text-[13.5px] font-semibold text-white transition hover:bg-white/22 focus-visible:ring-2 focus-visible:ring-white"
        >
          {copyState === "copied" ? (
            <Check size={15} className="text-emerald-400" />
          ) : (
            <Copy size={15} />
          )}
          <span className="hidden sm:inline">
            {copyState === "copied" ? "Copied" : "Copy name"}
          </span>
        </button>
        <span aria-live="polite" className="sr-only">
          {copyState === "copied"
            ? "File path copied"
            : copyState === "failed"
              ? "Could not copy the file path"
              : ""}
        </span>
        <button className="send-action" onClick={() => onSend(item)}>
          Send to phone
        </button>
        {onSave && (
          <button
            type="button"
            onClick={() => onSave(item)}
            className="flex shrink-0 items-center gap-1.5 rounded-full bg-[#0a84ff] px-4 py-2 text-[13.5px] font-semibold text-white shadow-[0_6px_20px_rgba(10,132,255,0.45)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-white"
          >
            <Download size={15} /> Save
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          aria-label="Close preview"
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white/12 text-white transition hover:bg-white/22 focus-visible:ring-2 focus-visible:ring-white"
        >
          <X size={18} />
        </button>
      </header>

      <div className="row viewer" onClick={(e) => e.stopPropagation()}>
        <button aria-pressed={slides} onClick={() => start(!slides)}>
          {slides ? "Pause" : "Slideshow · P"}
        </button>
        {item.companion_path && (
          <button onClick={() => play(!motion)}>
            {motion ? "Show still" : "Play Live Photo"}
          </button>
        )}
        {item.kind !== "video" && !motion && (
          <button
            onClick={() => {
              scale(zoom === 4 ? 1 : zoom * 2);
              move([0, 0]);
            }}
          >
            Zoom · {zoom}×
          </button>
        )}
        <button onClick={() => showBooks(!organize)}>Collections</button>
        <button
          aria-pressed={books[0].ids.includes(item.id)}
          onClick={() => {
            const ids = new Set(books[0].ids);
            if (!ids.delete(item.id)) ids.add(item.id);
            change([{ ...books[0], ids: [...ids] }, ...books.slice(1)]);
          }}
        >
          ★ Favourite
        </button>
        {organize && (
          <Collections
            {...{ books, change, active, setActive }}
            selection={[item]}
          />
        )}
      </div>
      {copyState === "failed" && (
        <p
          role="alert"
          className="glass-soft mx-4 mt-3 truncate rounded-[16px] px-4 py-2.5 text-[13px] font-medium text-white"
          onClick={(e) => e.stopPropagation()}
        >
          Couldn’t copy automatically — the file path is:{" "}
          {item.path || item.name}
        </p>
      )}

      <div className="relative flex min-h-0 flex-1 items-center justify-center px-16 pb-6">
        {!loaded && !motion && item.kind !== "video" && (
          <Loader2 className="absolute animate-spin text-white/70" size={34} />
        )}
        {item.kind === "video" || motion ? (
          <video
            key={item.id}
            src={
              motion
                ? previewUrl(deviceId, item.id).replace(/preview$/, "motion")
                : previewUrl(deviceId, item.id)
            }
            controls
            autoPlay
            playsInline
            onClick={(e) => e.stopPropagation()}
            className="rise-in max-h-full max-w-full rounded-[16px] shadow-2xl"
          />
        ) : (
          <img
            key={item.id}
            src={previewUrl(deviceId, item.id)}
            style={{
              touchAction: "none",
              transform: `translate(${position[0]}px,${position[1]}px) scale(${zoom})`,
              cursor: zoom > 1 ? "grab" : "zoom-in",
            }}
            onDoubleClick={() => {
              scale(zoom === 1 ? 2 : 1);
              move([0, 0]);
            }}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              drag.current = [e.clientX, e.clientY, ...position];
            }}
            onPointerMove={(e) => {
              if (drag.current && zoom > 1) {
                const [x, y, a, b] = drag.current;
                move([a + e.clientX - x, b + e.clientY - y]);
              }
            }}
            onLostPointerCapture={(e) => {
              if (drag.current && zoom === 1) {
                const dx = e.clientX - drag.current[0];
                if (Math.abs(dx) > 65) dx > 0 ? prev() : next();
              }
              drag.current = null;
            }}
            alt={item.name}
            draggable={false}
            onLoad={() => setLoaded(true)}
            onClick={(e) => e.stopPropagation()}
            className={`max-h-full max-w-full rounded-[16px] object-contain shadow-2xl transition-opacity duration-300 ${
              loaded ? "opacity-100" : "opacity-0"
            }`}
          />
        )}

        {showInfo && (
          <aside
            className="glass rise-in absolute top-2 right-16 z-10 w-72 rounded-[24px] p-5 text-white"
            onClick={(e) => e.stopPropagation()}
            aria-label="Photo information"
          >
            <h3 className="truncate text-[15px] font-bold">{item.name}</h3>
            {!info ? (
              <p className="mt-3 flex items-center gap-2 text-[13.5px] text-white/70">
                <Loader2 size={15} className="animate-spin" /> Reading photo
                info…
              </p>
            ) : (
              <dl className="mt-3 space-y-2 text-[13.5px]">
                {[
                  ["Taken", info.date_taken || formatDate(item.modified_at)],
                  [
                    "Import",
                    imported
                      ? imported.has(item.id)
                        ? "Saved"
                        : "New"
                      : "Unknown",
                  ],
                  item.companion_path && [
                    "Live motion",
                    item.companion_path.split("/").pop(),
                  ],
                  info.shutter && ["Shutter", info.shutter],
                  ["Size", formatBytes(info.size_bytes ?? totalSize)],
                  info.width && [
                    "Dimensions",
                    `${info.width} × ${info.height}`,
                  ],
                  info.camera && ["Camera", info.camera],
                  info.lens && ["Lens", info.lens],
                  info.focal_length && ["Focal length", info.focal_length],
                  info.aperture && ["Aperture", info.aperture],
                  info.iso && ["ISO", info.iso],
                  ["Location on phone", item.path],
                ]
                  .filter(Boolean)
                  .map(([label, value]) => (
                    <div key={label} className="flex justify-between gap-4">
                      <dt className="shrink-0 text-white/55">{label}</dt>
                      <dd className="truncate text-right font-medium">
                        {value}
                      </dd>
                    </div>
                  ))}
                {info.has_location && (
                  <p className="flex items-center gap-1.5 pt-1 text-[12.5px] text-white/60">
                    <MapPin size={13} /> Has location data (coordinates stay
                    private)
                  </p>
                )}
              </dl>
            )}
          </aside>
        )}
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            prev();
          }}
          disabled={index === 0}
          aria-label="Previous"
          className="absolute left-4 flex h-11 w-11 items-center justify-center rounded-full bg-white/12 text-white backdrop-blur-md transition hover:bg-white/22 focus-visible:ring-2 focus-visible:ring-white disabled:opacity-30"
        >
          <ChevronLeft size={22} />
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            next();
          }}
          disabled={index === items.length - 1}
          aria-label="Next"
          className="absolute right-4 flex h-11 w-11 items-center justify-center rounded-full bg-white/12 text-white backdrop-blur-md transition hover:bg-white/22 focus-visible:ring-2 focus-visible:ring-white disabled:opacity-30"
        >
          <ChevronRight size={22} />
        </button>
      </div>
    </div>
  );
}
