import { useThumbnail } from "../thumbnails";
import {
  memo,
  useCallback,
  useLayoutEffect,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Check, ImageOff, Play, Sparkles } from "lucide-react";
import { thumbUrl } from "../lib.js";

const HEADER_HEIGHT = 52;
const GAP = 10;
const OVERSCAN_PX = 300;

const Tile = memo(function Tile({
  deviceId,
  item,
  size,
  selectionMode,
  selected,
  onTileClick,
  onTileMouseDown,
  onTileMouseEnter,
}) {
  const [ref, src] = useThumbnail(thumbUrl(deviceId, item.id));
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  return (
    <button
      type="button"
      ref={ref}
      data-item-id={item.id}
      onClick={(e) => onTileClick(item, e)}
      onMouseDown={(e) => onTileMouseDown(item, e)}
      onMouseEnter={() => onTileMouseEnter(item)}
      aria-label={
        selectionMode
          ? `${selected ? "Deselect" : "Select"} ${item.name}`
          : `Open ${item.name}`
      }
      aria-pressed={selectionMode ? selected : undefined}
      className={`group relative block overflow-hidden rounded-[14px] bg-neutral-200/70 text-left shadow-[0_1px_3px_rgba(0,0,0,0.12)] outline-none transition-transform duration-200 ease-out focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2 dark:bg-neutral-800 ${
        selectionMode ? "cursor-pointer" : "hover:z-10 hover:scale-[1.025]"
      } ${selected ? "ring-[3px] ring-[#0a84ff] ring-inset" : ""}`}
      style={{ width: size, height: size }}
    >
      {!failed && src !== false ? (
        <img
          src={src || undefined}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
          className={`h-full w-full object-cover transition-opacity duration-300 ${
            loaded ? "opacity-100" : "opacity-0"
          }`}
        />
      ) : (
        <span className="flex h-full w-full flex-col items-center justify-center gap-1 text-neutral-400">
          <ImageOff size={22} strokeWidth={1.5} />
          <span className="px-2 text-center text-[10px] font-medium">
            {item.name}
          </span>
        </span>
      )}
      {!loaded && !failed && src !== false && (
        <span className="skeleton absolute inset-0" aria-hidden />
      )}
      {item.kind === "video" && (
        <span className="absolute right-2 bottom-2 flex items-center gap-1 rounded-full bg-black/55 px-2 py-0.5 text-[11px] font-semibold text-white ">
          <Play size={11} fill="currentColor" /> Video
        </span>
      )}
      {item.kind === "live_photo" && (
        <span className="absolute top-2 left-2 flex items-center gap-1 rounded-full bg-black/45 px-2 py-0.5 text-[11px] font-semibold text-white ">
          <Sparkles size={11} /> Live
        </span>
      )}
      <span className="pointer-events-none absolute inset-x-0 bottom-0 truncate bg-gradient-to-t from-black/55 to-transparent px-2.5 pt-6 pb-1.5 text-[11px] font-medium text-white opacity-0 transition-opacity duration-200 group-hover:opacity-100">
        {item.name}
      </span>
      {selectionMode && (
        <span
          aria-hidden
          className={`absolute top-2 right-2 flex h-6 w-6 items-center justify-center rounded-full border-2 transition-all duration-200 ${
            selected
              ? "check-pop scale-100 border-white bg-[#0a84ff] text-white shadow-[0_2px_10px_rgba(10,132,255,0.55)]"
              : "scale-90 border-white/85 bg-black/25 text-transparent backdrop-blur-sm"
          }`}
        >
          <Check size={14} strokeWidth={3.2} />
        </span>
      )}
    </button>
  );
});

/**
 * Virtualized date-grouped grid. Only rows near the viewport are mounted,
 * so a 14,000-item library scrolls like a 100-item one.
 */
export default function VirtualGrid({
  deviceId,
  groups,
  tileSize,
  resetKey,
  selectionMode = false,
  selectedIds,
  onOpen,
  onToggleSelect,
  onDragSelect,
  onSelectGroup,
}) {
  const scrollRef = useRef(null);
  const [width, setWidth] = useState(900);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewportH, setViewportH] = useState(700);
  const dragRef = useRef(null); // { select: boolean, moved: boolean }
  const suppressClickRef = useRef(0);

  useEffect(() => {
    const stop = () => {
      if (dragRef.current?.moved) suppressClickRef.current = Date.now();
      dragRef.current = null;
    };
    window.addEventListener("mouseup", stop);
    return () => window.removeEventListener("mouseup", stop);
  }, []);

  const handlers = useRef({});
  const click = useCallback((...args) => handlers.current.click(...args), []);
  const down = useCallback((...args) => handlers.current.down(...args), []);
  const enter = useCallback((...args) => handlers.current.enter(...args), []);
  useLayoutEffect(() => {
    handlers.current = {
      click: handleTileClick,
      down: handleTileMouseDown,
      enter: handleTileMouseEnter,
    };
  });
  const handleTileClick = (item, event) => {
    if (Date.now() - suppressClickRef.current < 250) return;
    if (selectionMode) onToggleSelect?.(item, event);
    else onOpen?.(item);
  };

  const handleTileMouseDown = (item, event) => {
    if (!selectionMode || event.button !== 0 || event.shiftKey) return;
    dragRef.current = {
      select: !selectedIds?.has(item.id),
      moved: false,
      startId: item.id,
    };
  };

  const handleTileMouseEnter = (item) => {
    const drag = dragRef.current;
    if (!selectionMode || !drag || item.id === drag.startId) return;
    if (!drag.moved) {
      drag.moved = true;
      onDragSelect?.([drag.startId, item.id], drag.select);
    } else {
      onDragSelect?.([item.id], drag.select);
    }
  };

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const measure = () => {
      setWidth(el.clientWidth - 48); // horizontal padding
      setViewportH(el.clientHeight);
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = 0;
    setScrollTop(0);
  }, [resetKey]);

  const columns = Math.max(2, Math.floor((width + GAP) / (tileSize + GAP)));
  const actualTile = Math.floor((width - GAP * (columns - 1)) / columns);

  const rows = useMemo(() => {
    const out = [];
    let y = 0;
    for (const group of groups) {
      out.push({
        type: "header",
        label: group.label,
        count: group.items.length,
        items: group.items,
        y,
        height: HEADER_HEIGHT,
      });
      y += HEADER_HEIGHT;
      for (let i = 0; i < group.items.length; i += columns) {
        out.push({
          type: "tiles",
          items: group.items.slice(i, i + columns),
          y,
          height: actualTile + GAP,
        });
        y += actualTile + GAP;
      }
      y += 14; // breathing room between groups
    }
    return { rows: out, totalHeight: y + 24 };
  }, [groups, columns, actualTile]);

  let lo = 0,
    hi = rows.rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1,
      row = rows.rows[mid];
    if (row.y + row.height <= scrollTop - OVERSCAN_PX) lo = mid + 1;
    else hi = mid;
  }
  const visible = [];
  for (
    let i = lo;
    i < rows.rows.length &&
    rows.rows[i].y < scrollTop + viewportH + OVERSCAN_PX;
    i++
  )
    visible.push(rows.rows[i]);

  return (
    <div
      ref={scrollRef}
      onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
      className={`nice-scroll min-h-0 flex-1 overflow-y-auto ${selectionMode ? "select-none" : ""}`}
    >
      <div
        className="relative mx-auto px-6"
        style={{
          height: rows.totalHeight + (selectionMode ? 180 : 0),
          maxWidth: width + 48,
        }}
      >
        {visible.map((row, index) =>
          row.type === "header" ? (
            <div
              key={`h-${row.label}-${row.y}`}
              className="absolute right-6 left-6 flex items-baseline gap-2.5 pt-4"
              style={{ top: row.y, height: row.height }}
            >
              <h2
                title={row.label}
                className="truncate text-[19px] font-bold tracking-tight text-neutral-900 dark:text-white"
              >
                {row.label}
              </h2>
              <span className="text-[13px] font-medium text-neutral-500 dark:text-neutral-400">
                {row.count.toLocaleString()}{" "}
                {row.count === 1 ? "item" : "items"}
              </span>
              {selectionMode && (
                <button
                  type="button"
                  onClick={() => onSelectGroup?.(row.items)}
                  className="ml-auto rounded-full bg-[#0a84ff]/10 px-3 py-1 text-[12.5px] font-semibold text-[#0a84ff] transition hover:bg-[#0a84ff]/18 focus-visible:ring-2 focus-visible:ring-[#0a84ff]"
                >
                  {row.items.every((item) => selectedIds?.has(item.id))
                    ? "Deselect"
                    : "Select"}{" "}
                  <span className="hidden lg:inline">{row.label}</span>
                </button>
              )}
            </div>
          ) : (
            <div
              key={`r-${row.y}`}
              className="absolute right-6 left-6 flex"
              style={{ top: row.y, gap: GAP }}
            >
              {row.items.map((item) => (
                <Tile
                  key={item.id}
                  deviceId={deviceId}
                  item={item}
                  size={actualTile}
                  selectionMode={selectionMode}
                  selected={Boolean(selectedIds?.has(item.id))}
                  onTileClick={click}
                  onTileMouseDown={down}
                  onTileMouseEnter={enter}
                />
              ))}
            </div>
          ),
        )}
      </div>
    </div>
  );
}
