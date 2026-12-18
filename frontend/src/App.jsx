import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Cable,
  Clapperboard,
  Clock3,
  Download,
  FolderOpen,
  Images,
  ListChecks,
  Loader2,
  Moon,
  RefreshCw,
  Search,
  Settings,
  Smartphone,
  Sun,
  Wifi,
  X,
} from "lucide-react";
import VirtualGrid from "./components/VirtualGrid.jsx";
import Preview from "./components/Preview.jsx";
import SaveDialog from "./components/SaveDialog.jsx";
import { api, formatBytes, groupByDate, thumbUrl } from "./lib.js";

const NAV = [
  { id: "photos", label: "Photos", icon: Images },
  { id: "videos", label: "Videos", icon: Clapperboard },
  { id: "recents", label: "Recents", icon: Clock3 },
  { id: "albums", label: "Albums", icon: FolderOpen },
  { id: "device", label: "Device", icon: Smartphone },
  { id: "settings", label: "Settings", icon: Settings },
];

function useTheme() {
  const [theme, setTheme] = useState(() => localStorage.getItem("phonesync-theme") || "auto");
  useEffect(() => {
    localStorage.setItem("phonesync-theme", theme);
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () =>
      document.documentElement.classList.toggle(
        "dark",
        theme === "dark" || (theme === "auto" && media.matches),
      );
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
  return [theme, setTheme];
}

function StatusBadge({ device }) {
  if (!device) {
    return (
      <span className="flex items-center gap-1.5 text-[12px] font-medium text-neutral-500">
        <span className="h-2 w-2 rounded-full bg-neutral-400" /> No device
      </span>
    );
  }
  const styles = {
    connected: ["bg-emerald-500", "Connected"],
    trust_required: ["bg-amber-500", "Trust needed"],
    locked: ["bg-amber-500", "Locked"],
    unavailable: ["bg-red-500", "Unavailable"],
    disconnected: ["bg-neutral-400", "Disconnected"],
  };
  const [dot, label] = styles[device.status] || styles.unavailable;
  return (
    <span className="flex items-center gap-1.5 text-[12px] font-medium text-neutral-600 dark:text-neutral-300">
      <span className={`h-2 w-2 rounded-full ${dot}`} />
      {label}
      {device.connection === "usb" && " · USB"}
      {device.connection === "wifi" && " · Wi-Fi"}
    </span>
  );
}

function SkeletonGrid() {
  return (
    <div className="grid flex-1 grid-cols-3 gap-2.5 overflow-hidden p-6 sm:grid-cols-4 lg:grid-cols-6 xl:grid-cols-7">
      {Array.from({ length: 42 }).map((_, i) => (
        <div key={i} className="skeleton aspect-square rounded-[14px]" />
      ))}
    </div>
  );
}

function EmptyState({ device, pairing, onPair, error }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center px-8 text-center">
      <div className="rise-in flex max-w-md flex-col items-center">
        <div className="mb-6 flex h-24 w-24 items-center justify-center rounded-[28px] bg-white/70 shadow-[0_12px_40px_rgba(0,0,0,0.10)] backdrop-blur-xl dark:bg-white/8">
          <Smartphone size={44} strokeWidth={1.4} className="text-[#0a84ff]" />
        </div>
        <h2 className="text-[26px] font-bold tracking-tight text-neutral-900 dark:text-white">
          {device?.status === "trust_required"
            ? "Trust this computer"
            : device?.status === "locked"
              ? "Unlock your iPhone"
              : "Connect your iPhone"}
        </h2>
        <p className="mt-2.5 text-[15px] leading-relaxed text-neutral-500 dark:text-neutral-400">
          {error ||
            device?.message ||
            "Connect your iPhone with a cable, unlock it, and your photos will appear here. Nothing is copied until you choose to save."}
        </p>
        {device?.status === "trust_required" && (
          <button
            type="button"
            onClick={onPair}
            disabled={pairing}
            className="mt-6 flex items-center gap-2 rounded-full bg-[#0a84ff] px-6 py-2.5 text-[15px] font-semibold text-white shadow-[0_6px_20px_rgba(10,132,255,0.35)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2 disabled:opacity-60"
          >
            {pairing && <Loader2 size={17} className="animate-spin" />}
            {pairing ? "Waiting for Trust on iPhone…" : "Start pairing"}
          </button>
        )}
        <p className="mt-8 flex items-center gap-2 text-[13px] font-medium text-neutral-400">
          <Cable size={15} /> USB cable
          <span className="text-neutral-300 dark:text-neutral-600">·</span>
          <Wifi size={15} /> Wi-Fi upload arrives in Stage D
        </p>
      </div>
    </div>
  );
}

export default function App() {
  const [theme, setTheme] = useTheme();
  const [view, setView] = useState("photos");
  const [devices, setDevices] = useState([]);
  const [deviceError, setDeviceError] = useState(null);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState(null);
  const [pairing, setPairing] = useState(false);
  const [query, setQuery] = useState("");
  const [tileSize, setTileSize] = useState(152);
  const [album, setAlbum] = useState(null);
  const [previewIndex, setPreviewIndex] = useState(null);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState(() => new Set());
  const [saveItems, setSaveItems] = useState(null);
  const loadedForRef = useRef(null);
  const lastClickedRef = useRef(null);

  const device = devices[0] || null;
  const connected = device?.status === "connected";

  const loadPhotos = useCallback(async (deviceId, refresh = false) => {
    setLoading(true);
    setLoadError(null);
    try {
      const page = await api(
        `/api/devices/${encodeURIComponent(deviceId)}/photos?limit=20000${refresh ? "&refresh=true" : ""}`,
      );
      setItems(page.items);
      loadedForRef.current = deviceId;
    } catch (err) {
      setLoadError(err.message);
    } finally {
      setLoading(false);
    }
  }, []);

  // Live plug/unplug/trust updates.
  useEffect(() => {
    let source;
    const apply = (list, error) => {
      setDevices(list);
      setDeviceError(error || null);
    };
    api("/api/devices")
      .then((list) => apply(list))
      .catch((err) => apply([], err.message));
    source = new EventSource("/api/devices/events");
    source.addEventListener("devices", (event) => {
      const payload = JSON.parse(event.data);
      apply(
        payload.devices,
        payload.error ? `${payload.error.message} ${payload.error.action || ""}`.trim() : null,
      );
    });
    return () => source.close();
  }, []);

  useEffect(() => {
    if (connected && loadedForRef.current !== device.id) {
      loadPhotos(device.id);
    }
    if (!connected && loadedForRef.current) {
      loadedForRef.current = null;
      setItems([]);
      setPreviewIndex(null);
      setSelectionMode(false);
      setSelectedIds(new Set());
    }
  }, [connected, device?.id, loadPhotos]);

  const pair = async () => {
    if (!device) return;
    setPairing(true);
    try {
      await api(`/api/devices/${encodeURIComponent(device.id)}/pair`, { method: "POST" });
      const list = await api("/api/devices");
      setDevices(list);
    } catch (err) {
      setDeviceError(err.message);
    } finally {
      setPairing(false);
    }
  };

  const counts = useMemo(
    () => ({
      photos: items.filter((i) => i.kind !== "video").length,
      videos: items.filter((i) => i.kind === "video").length,
      live: items.filter((i) => i.kind === "live_photo").length,
      total: items.length,
      bytes: items.reduce((sum, i) => sum + i.size_bytes + (i.companion_size_bytes || 0), 0),
    }),
    [items],
  );

  const albums = useMemo(() => {
    const byFolder = new Map();
    for (const item of items) {
      const list = byFolder.get(item.folder) || [];
      list.push(item);
      byFolder.set(item.folder, list);
    }
    return [...byFolder.entries()]
      .map(([folder, list]) => ({ folder, items: list, cover: list[0] }))
      .sort((a, b) => b.items.length - a.items.length);
  }, [items]);

  const visibleItems = useMemo(() => {
    let list = items;
    if (view === "photos") list = list.filter((i) => i.kind !== "video");
    if (view === "videos") list = list.filter((i) => i.kind === "video");
    if (view === "recents") {
      const cutoff = Date.now() - 30 * 86400000;
      const recent = list.filter((i) => i.modified_at && new Date(i.modified_at) > cutoff);
      list = recent.length ? recent : list.slice(0, 500);
    }
    if (album) list = list.filter((i) => i.folder === album);
    if (query.trim()) {
      const q = query.trim().toLowerCase();
      list = list.filter((i) => i.name.toLowerCase().includes(q));
    }
    return list;
  }, [items, view, album, query]);

  const groups = useMemo(() => groupByDate(visibleItems), [visibleItems]);
  const showGrid = connected && ["photos", "videos", "recents"].includes(view);
  const title =
    view === "albums"
      ? "Albums"
      : view === "device"
        ? "Device"
        : view === "settings"
          ? "Settings"
          : album
            ? album.split("/").pop()
            : NAV.find((n) => n.id === view)?.label;

  const openItem = (item) => {
    const index = visibleItems.findIndex((i) => i.id === item.id);
    if (index >= 0) setPreviewIndex(index);
  };

  const exitSelection = useCallback(() => {
    setSelectionMode(false);
    setSelectedIds(new Set());
    lastClickedRef.current = null;
  }, []);

  useEffect(() => {
    if (!selectionMode) return;
    const onKey = (e) => {
      if (e.key === "Escape" && previewIndex === null && !saveItems) exitSelection();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectionMode, previewIndex, saveItems, exitSelection]);

  const toggleSelect = (item, event) => {
    const index = visibleItems.findIndex((i) => i.id === item.id);
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (event?.shiftKey && lastClickedRef.current !== null && index >= 0) {
        const [from, to] = [lastClickedRef.current, index].sort((a, b) => a - b);
        const select = !prev.has(item.id);
        for (let i = from; i <= to; i += 1) {
          if (select) next.add(visibleItems[i].id);
          else next.delete(visibleItems[i].id);
        }
      } else if (next.has(item.id)) {
        next.delete(item.id);
      } else {
        next.add(item.id);
      }
      return next;
    });
    if (index >= 0) lastClickedRef.current = index;
  };

  const dragSelect = (ids, select) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      for (const id of ids) {
        if (select) next.add(id);
        else next.delete(id);
      }
      return next;
    });
  };

  const selectGroup = (groupItems) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      const allSelected = groupItems.every((i) => prev.has(i.id));
      for (const item of groupItems) {
        if (allSelected) next.delete(item.id);
        else next.add(item.id);
      }
      return next;
    });
  };

  const selectedItems = useMemo(
    () => items.filter((i) => selectedIds.has(i.id)),
    [items, selectedIds],
  );
  const selectedBytes = selectedItems.reduce(
    (sum, i) => sum + i.size_bytes + (i.companion_size_bytes || 0),
    0,
  );

  return (
    <div className="flex h-full bg-[#f5f5f7] text-neutral-900 dark:bg-black dark:text-white">
      {/* Sidebar */}
      <aside className="flex w-[264px] shrink-0 flex-col border-r border-black/8 bg-white/65 backdrop-blur-2xl dark:border-white/10 dark:bg-[#1c1c1e]/80">
        <div className="px-5 pt-6 pb-4">
          <h1 className="text-[22px] font-bold tracking-tight">
            Phone<span className="text-[#0a84ff]">Sync</span>
          </h1>
          <p className="mt-0.5 text-[12.5px] font-medium text-neutral-500 dark:text-neutral-400">
            Your iPhone, on this computer
          </p>
        </div>

        <div className="mx-3 mb-4 rounded-[18px] bg-black/[0.045] p-3.5 dark:bg-white/[0.06]">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[12px] bg-[#0a84ff]/12 text-[#0a84ff]">
              <Smartphone size={20} />
            </div>
            <div className="min-w-0">
              <p className="truncate text-[14px] font-semibold">{device?.name || "No iPhone"}</p>
              <p className="truncate text-[12px] text-neutral-500 dark:text-neutral-400">
                {device ? [device.model, device.os_version].filter(Boolean).join(" · ") : "Plug in a cable"}
              </p>
            </div>
          </div>
          <div className="mt-2.5">
            <StatusBadge device={device} />
          </div>
        </div>

        <nav className="flex-1 space-y-0.5 px-3" aria-label="Library">
          {NAV.map(({ id, label, icon: Icon }) => {
            const active = view === id && !album;
            const count =
              id === "photos" ? counts.photos : id === "videos" ? counts.videos : id === "albums" ? albums.length : null;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  setView(id);
                  setAlbum(null);
                  exitSelection();
                }}
                aria-current={active ? "page" : undefined}
                className={`flex w-full items-center gap-2.5 rounded-[11px] px-3 py-[7px] text-[14.5px] transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                  active
                    ? "bg-[#0a84ff] font-semibold text-white shadow-[0_4px_14px_rgba(10,132,255,0.35)]"
                    : "font-medium text-neutral-700 hover:bg-black/[0.05] dark:text-neutral-200 dark:hover:bg-white/[0.07]"
                }`}
              >
                <Icon size={18} strokeWidth={active ? 2.2 : 1.9} />
                <span className="flex-1 text-left">{label}</span>
                {count !== null && connected && (
                  <span className={`text-[12px] tabular-nums ${active ? "text-white/85" : "text-neutral-400"}`}>
                    {count.toLocaleString()}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="px-5 py-4 text-[12px] leading-relaxed text-neutral-400">
          {connected ? (
            <>
              {counts.total.toLocaleString()} items · {formatBytes(counts.bytes)}
              <br />
              Nothing is copied until you save.
            </>
          ) : (
            "Local-first. Photos stay on your devices."
          )}
        </div>
      </aside>

      {/* Main */}
      <main className="relative flex min-w-0 flex-1 flex-col">
        <header className="z-20 flex items-center gap-3 border-b border-black/8 bg-[#f5f5f7]/80 px-6 py-3.5 backdrop-blur-2xl dark:border-white/10 dark:bg-black/60">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-[20px] font-bold tracking-tight">{title}</h2>
            {showGrid && connected && (
              <p className="text-[12.5px] font-medium text-neutral-500 dark:text-neutral-400">
                {visibleItems.length.toLocaleString()} items
                {album ? ` in ${album}` : ""}
                {query ? ` matching “${query}”` : ""}
              </p>
            )}
          </div>

          {showGrid && (
            <>
              <label className="relative hidden md:block">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-neutral-400"
                />
                <input
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Search filename"
                  aria-label="Search filename"
                  className="w-52 rounded-full bg-black/[0.06] py-2 pr-3 pl-9 text-[14px] outline-none transition placeholder:text-neutral-400 focus:w-64 focus:bg-white focus:ring-2 focus:ring-[#0a84ff]/60 dark:bg-white/[0.09] dark:focus:bg-white/[0.12]"
                />
              </label>
              <input
                type="range"
                min="104"
                max="264"
                step="8"
                value={tileSize}
                onChange={(e) => setTileSize(Number(e.target.value))}
                aria-label="Thumbnail size"
                className="hidden w-28 accent-[#0a84ff] lg:block"
              />
            </>
          )}

          {showGrid &&
            (selectionMode ? (
              <>
                <button
                  type="button"
                  onClick={() => setSelectedIds(new Set(visibleItems.map((i) => i.id)))}
                  className="rounded-full bg-black/[0.05] px-4 py-2 text-[13.5px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
                >
                  Select all
                </button>
                <button
                  type="button"
                  onClick={exitSelection}
                  className="rounded-full bg-[#0a84ff] px-4 py-2 text-[13.5px] font-semibold text-white transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff]"
                >
                  Done
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setSelectionMode(true)}
                className="flex items-center gap-1.5 rounded-full bg-black/[0.05] px-4 py-2 text-[13.5px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
              >
                <ListChecks size={16} /> Select
              </button>
            ))}

          <button
            type="button"
            onClick={() => device && loadPhotos(device.id, true)}
            disabled={!connected || loading}
            aria-label="Refresh library"
            className="flex h-9 w-9 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-40 dark:bg-white/[0.09] dark:hover:bg-white/[0.14]"
          >
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          </button>
          <button
            type="button"
            onClick={() => setTheme(theme === "dark" ? "light" : theme === "light" ? "auto" : "dark")}
            aria-label={`Theme: ${theme}. Activate to change.`}
            title={`Theme: ${theme}`}
            className="flex h-9 w-9 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09] dark:hover:bg-white/[0.14]"
          >
            {theme === "dark" ? <Moon size={16} /> : <Sun size={16} />}
          </button>
        </header>

        {!connected ? (
          <EmptyState device={device} pairing={pairing} onPair={pair} error={deviceError} />
        ) : loading && items.length === 0 ? (
          <>
            <p className="flex items-center gap-2 px-6 pt-5 text-[14px] font-medium text-neutral-500">
              <Loader2 size={16} className="animate-spin text-[#0a84ff]" />
              Reading your library from {device.name}… first scan of a large library takes a moment.
            </p>
            <SkeletonGrid />
          </>
        ) : loadError ? (
          <EmptyState device={device} pairing={pairing} onPair={pair} error={loadError} />
        ) : view === "albums" && !album ? (
          <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
            <p className="mb-5 max-w-xl text-[14px] leading-relaxed text-neutral-500 dark:text-neutral-400">
              These are the DCIM folders on your iPhone. True Photos albums need the library
              database, which USB file access does not expose.
            </p>
            <div className="grid grid-cols-2 gap-5 md:grid-cols-3 xl:grid-cols-4">
              {albums.map(({ folder, items: albumItems, cover }) => (
                <button
                  key={folder}
                  type="button"
                  onClick={() => {
                    setAlbum(folder);
                    setView("photos");
                  }}
                  className="group text-left outline-none focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2"
                >
                  <span className="block overflow-hidden rounded-[18px] shadow-[0_8px_28px_rgba(0,0,0,0.14)]">
                    <img
                      src={thumbUrl(device.id, cover.id, 600)}
                      alt=""
                      loading="lazy"
                      className="aspect-[4/3] w-full object-cover transition-transform duration-300 group-hover:scale-[1.04]"
                    />
                  </span>
                  <span className="mt-2.5 block text-[15px] font-semibold">{folder.split("/").pop()}</span>
                  <span className="block text-[13px] text-neutral-500">
                    {albumItems.length.toLocaleString()} items · {folder}
                  </span>
                </button>
              ))}
            </div>
          </div>
        ) : view === "device" ? (
          <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
            <div className="rise-in max-w-2xl rounded-[24px] bg-white/75 p-7 shadow-[0_12px_44px_rgba(0,0,0,0.08)] backdrop-blur-xl dark:bg-white/[0.06]">
              <div className="flex items-center gap-4">
                <div className="flex h-16 w-16 items-center justify-center rounded-[20px] bg-[#0a84ff]/12 text-[#0a84ff]">
                  <Smartphone size={32} strokeWidth={1.6} />
                </div>
                <div>
                  <h3 className="text-[22px] font-bold tracking-tight">{device.name}</h3>
                  <p className="text-[14px] text-neutral-500">
                    {[device.model, device.os_version].filter(Boolean).join(" · ")}
                  </p>
                  <div className="mt-1">
                    <StatusBadge device={device} />
                  </div>
                </div>
              </div>
              <dl className="mt-7 grid grid-cols-2 gap-4 sm:grid-cols-4">
                {[
                  ["Photos", counts.photos],
                  ["Videos", counts.videos],
                  ["Live Photos", counts.live],
                  ["Library size", formatBytes(counts.bytes)],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-[16px] bg-black/[0.04] p-4 dark:bg-white/[0.05]">
                    <dt className="text-[12px] font-semibold tracking-wide text-neutral-500 uppercase">{label}</dt>
                    <dd className="mt-1 text-[20px] font-bold tabular-nums">
                      {typeof value === "number" ? value.toLocaleString() : value}
                    </dd>
                  </div>
                ))}
              </dl>
              <p className="mt-6 text-[14px] leading-relaxed text-neutral-500 dark:text-neutral-400">
                PhoneSync reads photo metadata and thumbnails on demand and keeps them in memory
                only. Originals are copied only when you select items and save them.
              </p>
            </div>
          </div>
        ) : view === "settings" ? (
          <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
            <div className="rise-in max-w-2xl rounded-[24px] bg-white/75 p-7 shadow-[0_12px_44px_rgba(0,0,0,0.08)] backdrop-blur-xl dark:bg-white/[0.06]">
              <h3 className="text-[18px] font-bold tracking-tight">Appearance</h3>
              <div className="mt-4 flex rounded-full bg-black/[0.06] p-1 dark:bg-white/[0.09]" role="group" aria-label="Theme">
                {["auto", "light", "dark"].map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setTheme(option)}
                    aria-pressed={theme === option}
                    className={`flex-1 rounded-full py-2 text-[14px] font-semibold capitalize transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                      theme === option
                        ? "bg-white text-neutral-900 shadow dark:bg-neutral-700 dark:text-white"
                        : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
                    }`}
                  >
                    {option}
                  </button>
                ))}
              </div>
              <p className="mt-6 text-[14px] leading-relaxed text-neutral-500 dark:text-neutral-400">
                Your last save folder and format choices are remembered automatically and
                pre-filled in the save dialog. Full settings arrive with polish in Stage E.
              </p>
            </div>
          </div>
        ) : visibleItems.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center px-8 text-center">
            <Images size={44} strokeWidth={1.3} className="mb-4 text-neutral-300 dark:text-neutral-600" />
            <h3 className="text-[20px] font-bold tracking-tight">Nothing here</h3>
            <p className="mt-1.5 max-w-sm text-[14.5px] text-neutral-500">
              {query
                ? `No filenames match “${query}”.`
                : "No items in this view. iCloud-only photos appear after they download to the iPhone."}
            </p>
          </div>
        ) : (
          <VirtualGrid
            deviceId={device.id}
            groups={groups}
            tileSize={tileSize}
            onOpen={openItem}
            resetKey={`${view}-${album || ""}-${query}`}
            selectionMode={selectionMode}
            selectedIds={selectedIds}
            onToggleSelect={toggleSelect}
            onDragSelect={dragSelect}
            onSelectGroup={selectGroup}
          />
        )}
      </main>

      {selectionMode && selectedItems.length > 0 && !saveItems && (
        <div
          className="bar-rise fixed bottom-6 left-[calc(50%+132px)] z-40 flex -translate-x-1/2 items-center gap-4 rounded-full border border-white/40 bg-white/75 py-2.5 pr-2.5 pl-6 shadow-[0_18px_50px_rgba(0,0,0,0.28)] backdrop-blur-2xl dark:border-white/15 dark:bg-[#2c2c2e]/85"
          role="region"
          aria-label="Selection actions"
        >
          <p className="text-[14.5px] font-semibold whitespace-nowrap tabular-nums">
            {selectedItems.length.toLocaleString()} selected
            <span className="ml-2 font-medium text-neutral-500 dark:text-neutral-400">
              {formatBytes(selectedBytes)}
            </span>
          </p>
          <button
            type="button"
            onClick={() => setSelectedIds(new Set())}
            aria-label="Clear selection"
            className="flex h-9 w-9 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.1] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.1]"
          >
            <X size={16} />
          </button>
          <button
            type="button"
            onClick={() => setSaveItems(selectedItems)}
            className="flex items-center gap-2 rounded-full bg-[#0a84ff] px-6 py-2.5 text-[15px] font-semibold text-white shadow-[0_8px_24px_rgba(10,132,255,0.45)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2"
          >
            <Download size={17} /> Save
          </button>
        </div>
      )}

      {previewIndex !== null && device && (
        <Preview
          deviceId={device.id}
          items={visibleItems}
          index={previewIndex}
          onClose={() => setPreviewIndex(null)}
          onNavigate={setPreviewIndex}
          onSave={(item) => setSaveItems([item])}
        />
      )}

      {saveItems && device && (
        <SaveDialog
          deviceId={device.id}
          items={saveItems}
          onClose={() => setSaveItems(null)}
          onDone={() => exitSelection()}
        />
      )}
    </div>
  );
}
