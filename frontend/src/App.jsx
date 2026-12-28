import {
  Albums,
  Cleanup,
  Collections,
  Compare,
  Filters,
  Insights,
} from "./components/Library";
import { bytes, day, matches, read, write } from "./library";
import {
  Star,
  History,
  Brush,
  CalendarDays,
  Shuffle,
  HardDrive,
  LayoutGrid,
} from "lucide-react";
import {
  lazy,
  useDeferredValue,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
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
  Sparkles,
  RefreshCw,
  Search,
  Settings,
  Smartphone,
  Sun,
  Wifi,
  X,
} from "lucide-react";
import VirtualGrid from "./components/VirtualGrid.jsx";
import Notices from "./components/Notices";
import { tell } from "./actions";
const TransferCenter = lazy(() => import("./components/TransferCenter"));
const SendDialog = lazy(() => import("./components/SendDialog"));
const Preview = lazy(() => import("./components/Preview.jsx"));
const SaveDialog = lazy(() => import("./components/SaveDialog.jsx"));
const WifiUpload = lazy(() => import("./components/WifiUpload.jsx"));
const SettingsPage = lazy(() => import("./components/SettingsPage.jsx"));
import { CoffeeButton } from "./components/CoffeeModal.jsx";
import { api, formatBytes, groupByDate, thumbUrl } from "./lib.js";

const NAV = [
  { id: "library", label: "All media", icon: LayoutGrid },
  { id: "today", label: "On This Day", icon: CalendarDays },
  { id: "shuffle", label: "Shuffle", icon: Shuffle },
  { id: "largest", label: "Largest files", icon: HardDrive },
  { id: "collections", label: "Collections", icon: Star },
  { id: "cleanup", label: "Cleanup", icon: Brush },
  { id: "activity", label: "Activity", icon: History },
  { id: "photos", label: "Photos", icon: Images },
  { id: "videos", label: "Videos", icon: Clapperboard },
  { id: "recents", label: "Recents", icon: Clock3 },
  { id: "albums", label: "Albums", icon: FolderOpen },
  { id: "wifi", label: "Wi-Fi Upload", icon: Wifi },
  { id: "device", label: "Device", icon: Smartphone },
  { id: "settings", label: "Settings", icon: Settings },
];

function useTheme() {
  // `theme` is the stored preference: "auto" | "light" | "dark".
  // `effectiveTheme` is what is actually on screen right now, resolving
  // "auto" against the OS. The toolbar toggles against the effective
  // theme so one click always flips visibly (previously it cycled
  // dark -> light -> auto, so from auto-dark the first click landed on
  // explicit dark and nothing appeared to change). Auto stays available
  // in Settings.
  const [theme, setTheme] = useState(
    () => localStorage.getItem("phonesync-theme") || "auto",
  );
  const [systemDark, setSystemDark] = useState(
    () => window.matchMedia("(prefers-color-scheme: dark)").matches,
  );
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const onChange = (event) => setSystemDark(event.matches);
    setSystemDark(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);
  const effectiveTheme =
    theme === "dark" || (theme === "auto" && systemDark) ? "dark" : "light";
  useEffect(() => {
    localStorage.setItem("phonesync-theme", theme);
    document.documentElement.classList.toggle(
      "dark",
      effectiveTheme === "dark",
    );
  }, [theme, effectiveTheme]);
  const toggleTheme = useCallback(() => {
    const next = effectiveTheme === "dark" ? "light" : "dark";
    setTheme(next);
    // Keep the backend copy in sync so opening Settings (which reads
    // /api/settings) does not revert the toolbar choice.
    api("/api/settings", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ theme: next }),
    }).catch(() => {});
  }, [effectiveTheme]);
  return [theme, setTheme, effectiveTheme, toggleTheme];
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
              : device?.status === "unavailable"
                ? "iPhone unavailable"
                : error
                  ? "USB check failed"
                  : "Connect your iPhone"}
        </h2>
        {error ? (
          <div
            role="alert"
            className="mt-4 w-full rounded-[18px] border border-amber-500/30 bg-amber-500/10 px-4 py-3.5 text-left text-[14px] leading-relaxed text-amber-900 dark:text-amber-100"
          >
            <p className="font-semibold">
              PhoneSync could not check for a USB iPhone.
            </p>
            <p className="mt-1">{error}</p>
            <p className="mt-2 text-amber-800/80 dark:text-amber-100/75">
              On Windows, keep Apple Devices installed, unlock the iPhone, tap
              Trust if asked, then replug the cable.
            </p>
          </div>
        ) : (
          <p className="mt-2.5 text-[15px] leading-relaxed text-neutral-500 dark:text-neutral-400">
            {device?.message ||
              "Connect your iPhone with a cable, unlock it, and your photos will appear here. Nothing is copied until you choose to save."}
          </p>
        )}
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
          <Wifi size={15} /> or use Wi-Fi Upload — no cable needed
        </p>
      </div>
    </div>
  );
}

export default function App() {
  const [theme, setTheme, effectiveTheme, toggleTheme] = useTheme();
  const [view, setView] = useState("library");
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
  const [mediaFilter, setMediaFilter] = useState("all");
  const [importedKeys, setImportedKeys] = useState(null); // Set of item ids, null = unknown
  const [newOnly, setNewOnly] = useState(false);
  const [yearFilter, setYearFilter] = useState("all");
  const [sortOrder, setSortOrder] = useState("newest");
  const [showOnboarding, setShowOnboarding] = useState(
    () => !localStorage.getItem("phonesync-onboarded"),
  );
  const loadedForRef = useRef(null);
  const lastClickedRef = useRef(null);

  const device = devices[0] || null;
  const connected = device?.status === "connected";

  const [advanced, setAdvanced] = useState({});
  const [metadata, setMetadata] = useState({});
  const [active, setActive] = useState("Favourites");
  const [revision, revise] = useState(0);
  const key = "collections:" + device?.id;
  const books = useMemo(
    () => read(key, [{ name: "Favourites", ids: [] }]),
    [key, revision],
  );
  const [sharing, send] = useState(null);
  const [pairItems, setPair] = useState(null);
  const [scanKind, kind] = useState("exact");
  const [signals, setSignals] = useState({});
  const currentState = useRef();
  currentState.current = {
    key,
    selectedIds,
    view,
    query,
    mediaFilter,
    yearFilter,
    newOnly,
    advanced,
    selectionMode,
  };
  const change = (list) => {
    if (write(key, list)) {
      revise((n) => n + 1);
      tell("Local collection updated", "collection", () => {
        if (
          JSON.stringify(read(key, [])) !== JSON.stringify(list) ||
          !write(key, books)
        )
          throw new Error("The collection changed. Could not undo.");
        setActive(active);
        revise((n) => n + 1);
      });
    }
  };
  const bookProps = { books, active, setActive, change };
  const members = useMemo(
    () => new Set((books.find((b) => b.name === active) || books[0]).ids),
    [books, active],
  );
  const [compare, setCompare] = useState(false);
  const [review, setReview] = useState(false);
  const [duplicates, setDuplicates] = useState(null);
  const [seed, shuffle] = useState(0);
  const [recoveries, pending] = useState(0);
  useEffect(() => {
    api("/api/transfers")
      .then((jobs) =>
        pending(jobs.filter((j) => j.remaining && !j.progress).length),
      )
      .catch(() => {});
  }, [view, saveItems]);
  const [off, turnOff] = useState(false);
  const [menu, setMenu] = useState(false);
  const deferred = useDeferredValue(query);
  const sequence = useRef(0);
  useEffect(() => {
    if (off) return;
    const beat = () =>
      api("/api/heartbeat", { method: "POST" })
        .then((r) => {
          if (!r.running) turnOff(true);
        })
        .catch(() => {});
    beat();
    const timer = setInterval(beat, 18000);
    return () => clearInterval(timer);
  }, [off]);
  function go(id) {
    setMenu(false);
    setAlbum(null);
    exitSelection();
    setReview(false);
    setQuery("");
    setAdvanced({});
    setYearFilter("all");
    setNewOnly(false);
    setMediaFilter(id === "screenshots" ? "screenshots" : "all");
    setView(id === "screenshots" ? "library" : id);
    if (id === "shuffle") shuffle((n) => n + 1);
  }
  const loadPhotos = useCallback(async (deviceId, refresh = false) => {
    const ticket = ++sequence.current;
    setLoading(true);
    setLoadError(null);
    try {
      const page = await api(
        `/api/devices/${encodeURIComponent(deviceId)}/photos?limit=20000${refresh ? "&refresh=true" : ""}`,
      );
      if (ticket !== sequence.current) return;
      setDuplicates(null);
      setSignals({});
      setMetadata({});
      setReview(false);
      setItems(page.items);
      loadedForRef.current = deviceId;
    } catch (err) {
      if (ticket === sequence.current) setLoadError(err.message);
    } finally {
      if (ticket === sequence.current) setLoading(false);
    }
  }, []);

  const loadImportIndex = useCallback(async (deviceId) => {
    try {
      const data = await api(
        `/api/import-index?device_id=${encodeURIComponent(deviceId)}`,
      );
      setImportedKeys(new Set(data?.imported_keys || []));
    } catch {
      setImportedKeys(null); // unknown — New-only stays disabled rather than guessing
    }
  }, []);

  // Live plug/unplug/trust updates.
  useEffect(() => {
    if (off) return;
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
        payload.error
          ? `${payload.error.message} ${payload.error.action || ""}`.trim()
          : null,
      );
    });
    return () => source.close();
  }, [off]);

  useEffect(() => {
    if (connected && loadedForRef.current !== device.id) {
      loadPhotos(device.id);
      loadImportIndex(device.id);
    }
    if (
      !connected ||
      (loadedForRef.current && loadedForRef.current !== device.id)
    ) {
      if (!connected) sequence.current++;
      setSaveItems(null);
      send(null);
      setPair(null);
      setCompare(false);
      setDuplicates(null);
      setSignals({});
      setMetadata({});
      loadedForRef.current = null;
      setItems([]);
      setPreviewIndex(null);
      setSelectionMode(false);
      setSelectedIds(new Set());
      setImportedKeys(null);
      setNewOnly(false);
    }
  }, [connected, device?.id, loadPhotos, loadImportIndex]);

  const pair = async () => {
    if (!device) return;
    setPairing(true);
    try {
      await api(`/api/devices/${encodeURIComponent(device.id)}/pair`, {
        method: "POST",
      });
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
      bytes: items.reduce(
        (sum, i) => sum + i.size_bytes + (i.companion_size_bytes || 0),
        0,
      ),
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

  const queue = review ? selectedIds : null;
  const visibleItems = useMemo(() => {
    let list = items;
    if (view === "cleanup" && queue)
      return items.filter((i) => queue.has(i.id));
    if (view === "cleanup" && duplicates) list = duplicates.flat();
    if (view === "collections") list = list.filter((i) => members.has(i.id));
    if (view === "today") {
      const now = day({ modified_at: Date.now() });
      list = list.filter(
        (i) => day(i).slice(5) === now.slice(5) && day(i) !== now,
      );
    }
    if (Object.keys(advanced).length)
      list = list.filter((i) => matches(i, advanced, metadata[i.id]));
    if (view === "photos") list = list.filter((i) => i.kind !== "video");
    if (view === "videos") list = list.filter((i) => i.kind === "video");
    if (view === "recents") {
      const cutoff = Date.now() - 30 * 86400000;
      const recent = list.filter(
        (i) => i.modified_at && new Date(i.modified_at) > cutoff,
      );
      list = recent.length ? recent : list.slice(0, 500);
    }
    if (mediaFilter === "photos") list = list.filter((i) => i.kind === "photo");
    if (mediaFilter === "videos") list = list.filter((i) => i.kind === "video");
    if (mediaFilter === "live")
      list = list.filter((i) => i.kind === "live_photo");
    if (mediaFilter === "screenshots")
      list = list.filter((i) => i.is_screenshot);
    if (newOnly && importedKeys)
      list = list.filter((i) => !importedKeys.has(i.id));
    if (yearFilter !== "all")
      list = list.filter(
        (i) =>
          i.modified_at &&
          new Date(i.modified_at).getFullYear() === Number(yearFilter),
      );
    if (album) list = list.filter((i) => i.folder === album);
    if (deferred.trim()) {
      const q = deferred.trim().toLowerCase();
      list = list.filter((i) => i.name.toLowerCase().includes(q));
    }
    if (view === "largest" || (view === "cleanup" && !duplicates))
      return [...list].sort((a, b) => bytes(b) - bytes(a));
    if (view === "shuffle") {
      list = [...list];
      for (let i = list.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [list[i], list[j]] = [list[j], list[i]];
      }
      return list;
    }
    return sortOrder === "oldest" ? [...list].reverse() : list;
  }, [
    items,
    view,
    album,
    deferred,
    members,
    advanced,
    metadata,
    queue,
    duplicates,
    seed,
    mediaFilter,
    yearFilter,
    sortOrder,
    newOnly,
    importedKeys,
  ]);

  const newCount = useMemo(
    () =>
      importedKeys ? items.filter((i) => !importedKeys.has(i.id)).length : null,
    [items, importedKeys],
  );
  const visibleNewIds = useMemo(
    () =>
      importedKeys
        ? visibleItems.filter((i) => !importedKeys.has(i.id)).map((i) => i.id)
        : [],
    [visibleItems, importedKeys],
  );

  const years = useMemo(() => {
    const set = new Set();
    for (const item of items) {
      if (item.modified_at) set.add(new Date(item.modified_at).getFullYear());
    }
    return [...set].sort((a, b) => b - a);
  }, [items]);

  const byYear = useMemo(() => {
    const map = new Map();
    for (const item of items) {
      if (!item.modified_at) continue;
      const year = new Date(item.modified_at).getFullYear();
      map.set(year, (map.get(year) || 0) + 1);
    }
    return [...map.entries()].sort((a, b) => a[0] - b[0]);
  }, [items]);

  const groups = useMemo(() => {
    if (view === "cleanup" && duplicates && !review) {
      const ids = new Set(visibleItems.map((i) => i.id));
      return duplicates
        .map((g, i) => ({
          label:
            scanKind === "soft"
              ? "Possible blur"
              : (scanKind === "similar" ? "Similar " : "Match ") +
                (i + 1) +
                " · " +
                formatBytes(bytes(g[0])),
          items: g.filter((i) => ids.has(i.id)),
        }))
        .filter((g) => g.items.length);
    }
    return ["shuffle", "largest", "cleanup"].includes(view)
      ? [
          {
            label: review
              ? "Review queue"
              : view === "shuffle"
                ? "Random order"
                : "Largest first",
            items: visibleItems,
          },
        ]
      : groupByDate(visibleItems);
  }, [visibleItems, view, duplicates, review, scanKind]);
  useEffect(() => {
    lastClickedRef.current = null;
  }, [visibleItems]);
  const showGrid =
    connected &&
    [
      "photos",
      "videos",
      "recents",
      "library",
      "today",
      "largest",
      "shuffle",
      "cleanup",
      "collections",
    ].includes(view);
  const title =
    view === "albums"
      ? "Albums"
      : view === "device"
        ? "Device"
        : view === "settings"
          ? "Settings"
          : view === "wifi"
            ? "Wi-Fi Upload"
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
      if (
        !document.querySelector('[role="dialog"]') &&
        e.key === "Escape" &&
        !compare &&
        previewIndex === null &&
        !saveItems
      )
        exitSelection();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectionMode, compare, previewIndex, saveItems, exitSelection]);

  const toggleSelect = (item, event) => {
    const index = visibleItems.indexOf(item);
    const anchor = lastClickedRef.current;
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (event?.shiftKey && anchor !== null && index >= 0) {
        const [from, to] = [anchor, index].sort((a, b) => a - b);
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

  useEffect(() => {
    const onKey = (e) => {
      const typing = /INPUT|TEXTAREA|SELECT/.test(
        document.activeElement?.tagName || "",
      );
      if (
        document.querySelector('[role="dialog"]') ||
        typing ||
        previewIndex !== null ||
        saveItems
      )
        return;
      if (e.key === "?") go("settings");
      if ((e.key === "s" || e.key === "S") && showGrid) {
        if (selectionMode) exitSelection();
        else setSelectionMode(true);
      }
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key.toLowerCase() === "a" &&
        selectionMode
      ) {
        e.preventDefault();
        setSelectedIds(new Set(visibleItems.map((i) => i.id)));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    previewIndex,
    saveItems,
    showGrid,
    selectionMode,
    exitSelection,
    visibleItems,
  ]);

  const selectedItems = useMemo(
    () => items.filter((i) => selectedIds.has(i.id)),
    [items, selectedIds],
  );
  const selectedBytes = selectedItems.reduce(
    (sum, i) => sum + i.size_bytes + (i.companion_size_bytes || 0),
    0,
  );

  async function shutdown() {
    if (!confirm("Turn off PhoneSync and end Wi-Fi sharing?")) return;
    try {
      await api("/api/shutdown", { method: "POST" });
      turnOff(true);
    } catch (e) {
      alert(e.message);
    }
  }

  if (off)
    return (
      <div className="mesh-bg grid h-full place-items-center">
        <article
          role="status"
          className="glass rounded-3xl p-8 text-center dark:text-white"
        >
          <h1 className="text-2xl font-bold">PhoneSync is off</h1>
          <p>Close this tab and relaunch the app to reconnect.</p>
        </article>
      </div>
    );
  return (
    <div className="mesh-bg flex h-full text-neutral-900 dark:text-white">
      <Notices />
      {/* Sidebar */}
      <aside
        data-open={menu}
        className="side glass m-3 mr-0 flex w-[264px] shrink-0 flex-col rounded-[28px]"
      >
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
              <p className="truncate text-[14px] font-semibold">
                {device?.name || "No iPhone"}
              </p>
              <p className="truncate text-[12px] text-neutral-500 dark:text-neutral-400">
                {device
                  ? [device.model, device.os_version]
                      .filter(Boolean)
                      .join(" · ")
                  : "Plug in a cable"}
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
              id === "activity" && recoveries
                ? recoveries
                : id === "photos"
                  ? counts.photos
                  : id === "videos"
                    ? counts.videos
                    : id === "albums"
                      ? albums.length
                      : null;
            return (
              <button
                key={id}
                type="button"
                onClick={() => {
                  go(id);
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
                  <span
                    className={`text-[12px] tabular-nums ${active ? "text-white/85" : "text-neutral-400"}`}
                  >
                    {count.toLocaleString()}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="px-3 pt-2">
          <button className="power" onClick={shutdown}>
            Turn off PhoneSync
          </button>
          <CoffeeButton className="w-full" />
        </div>

        <div className="px-5 py-4 text-[12px] leading-relaxed text-neutral-400">
          {connected ? (
            <>
              {counts.total.toLocaleString()} items ·{" "}
              {formatBytes(counts.bytes)}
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
        <header className="glass-soft z-20 m-3 mb-0 flex items-center gap-3 rounded-[24px] px-6 py-3.5">
          <div className="min-w-0 flex-1">
            <button
              className="mobile-menu"
              aria-expanded={menu}
              onClick={() => setMenu(!menu)}
            >
              Menu
            </button>
            <h2 className="truncate text-[20px] font-bold tracking-tight">
              {title}
            </h2>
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
              <label className="relative block">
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
                  onClick={() =>
                    setSelectedIds(new Set(visibleItems.map((i) => i.id)))
                  }
                  className="rounded-full bg-black/[0.05] px-4 py-2 text-[13.5px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
                >
                  Select all
                </button>
                <button
                  type="button"
                  disabled={visibleNewIds.length === 0}
                  onClick={() =>
                    setSelectedIds(
                      (prev) => new Set([...prev, ...visibleNewIds]),
                    )
                  }
                  title={
                    importedKeys
                      ? "Add every not-yet-imported item in this view to the selection"
                      : "Import history unavailable"
                  }
                  className="flex items-center gap-1.5 rounded-full bg-black/[0.05] px-4 py-2 text-[13.5px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-40 dark:bg-white/[0.09]"
                >
                  <Sparkles size={15} className="text-[#bf5af2]" />
                  Select new
                  {visibleNewIds.length > 0 &&
                    ` (${visibleNewIds.length.toLocaleString()})`}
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
            onClick={() => {
              if (device) {
                loadPhotos(device.id, true);
                loadImportIndex(device.id);
              }
            }}
            disabled={!connected || loading}
            aria-label="Refresh library"
            className="flex h-9 w-9 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-40 dark:bg-white/[0.09] dark:hover:bg-white/[0.14]"
          >
            <RefreshCw size={16} className={loading ? "animate-spin" : ""} />
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={`Theme: ${theme}, currently ${effectiveTheme}. Switch to ${effectiveTheme === "dark" ? "light" : "dark"}.`}
            title={`Theme: ${theme} (${effectiveTheme}) — click for ${effectiveTheme === "dark" ? "light" : "dark"}`}
            className="flex h-9 w-9 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09] dark:hover:bg-white/[0.14]"
          >
            {effectiveTheme === "dark" ? <Moon size={16} /> : <Sun size={16} />}
          </button>
        </header>

        {showGrid && (
          <div className="glass-soft mx-3 mt-3 flex flex-wrap items-center gap-2 rounded-[20px] px-4 py-2.5">
            {[
              ["all", "All"],
              ["photos", "Photos"],
              ["videos", "Videos"],
              ["live", "Live"],
              ["screenshots", "Screenshots"],
            ].map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => setMediaFilter(value)}
                aria-pressed={mediaFilter === value}
                className={`spring rounded-full px-3.5 py-1.5 text-[13px] font-semibold focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                  mediaFilter === value
                    ? "bg-[#0a84ff] text-white shadow-[0_6px_18px_rgba(10,132,255,0.4)]"
                    : "bg-black/[0.05] hover:bg-black/[0.09] dark:bg-white/[0.09]"
                }`}
              >
                {label}
              </button>
            ))}
            <select
              value={yearFilter}
              onChange={(e) => setYearFilter(e.target.value)}
              aria-label="Filter by year"
              className="rounded-full bg-black/[0.05] px-3 py-1.5 text-[13px] font-semibold outline-none focus:ring-2 focus:ring-[#0a84ff] dark:bg-white/[0.09] dark:[&>option]:text-black"
            >
              <option value="all">All years</option>
              {years.map((year) => (
                <option key={year} value={year}>
                  {year}
                </option>
              ))}
            </select>
            <button
              type="button"
              hidden={["largest", "cleanup", "shuffle"].includes(view)}
              onClick={() =>
                setSortOrder(sortOrder === "newest" ? "oldest" : "newest")
              }
              className="spring rounded-full bg-black/[0.05] px-3.5 py-1.5 text-[13px] font-semibold hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
            >
              {sortOrder === "newest" ? "Newest first" : "Oldest first"}
            </button>
            <button
              type="button"
              role="switch"
              aria-checked={newOnly}
              disabled={!importedKeys}
              onClick={() => setNewOnly((v) => !v)}
              title={
                importedKeys
                  ? "Show only items you have not imported yet"
                  : "Import history unavailable"
              }
              className={`spring flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-semibold focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-40 ${
                newOnly
                  ? "bg-[#bf5af2] text-white shadow-[0_6px_18px_rgba(191,90,242,0.45)]"
                  : "bg-black/[0.05] hover:bg-black/[0.09] dark:bg-white/[0.09]"
              }`}
            >
              <Sparkles size={14} />
              New only
              {newCount !== null && (
                <span
                  className={`rounded-full px-1.5 py-px text-[11.5px] font-bold tabular-nums ${
                    newOnly
                      ? "bg-white/25 text-white"
                      : "bg-[#bf5af2]/15 text-[#bf5af2]"
                  }`}
                >
                  {newCount.toLocaleString()} new
                </span>
              )}
            </button>
            {(mediaFilter !== "all" ||
              yearFilter !== "all" ||
              query ||
              newOnly ||
              Object.keys(advanced).length > 0) && (
              <button
                type="button"
                onClick={() => {
                  tell("Filters cleared", "filters", () => {
                    const s = currentState.current;
                    if (
                      s.view !== view ||
                      s.query ||
                      s.mediaFilter !== "all" ||
                      s.yearFilter !== "all" ||
                      s.newOnly ||
                      Object.keys(s.advanced).length
                    )
                      throw new Error("Filters changed since clearing.");
                    setQuery(query);
                    setMediaFilter(mediaFilter);
                    setYearFilter(yearFilter);
                    setNewOnly(newOnly);
                    setAdvanced(advanced);
                  });
                  setAdvanced({});
                  setMediaFilter("all");
                  setYearFilter("all");
                  setQuery("");
                  setNewOnly(false);
                }}
                className="text-[13px] font-semibold text-[#0a84ff] hover:underline"
              >
                Clear filters
              </button>
            )}
          </div>
        )}

        {showGrid && (
          <Filters
            value={advanced}
            set={setAdvanced}
            snapshot={{ query, yearFilter, newOnly, mediaFilter, sortOrder }}
            restore={(p) => {
              setAdvanced(p.value);
              setQuery(p.query);
              setYearFilter(p.yearFilter);
              setMediaFilter(p.mediaFilter);
              setSortOrder(p.sortOrder);
              setNewOnly(p.newOnly);
            }}
          />
        )}
        {showGrid && view === "collections" && (
          <Collections {...bookProps} library={items} />
        )}
        {showGrid && view === "cleanup" && (
          <Cleanup
            {...{
              items,
              duplicates,
              setDuplicates,
              review,
              setReview,
              scanKind,
              kind,
              signals,
              setSignals,
            }}
            suggest={(ids) => {
              setSelectionMode(true);
              setSelectedIds(new Set(ids));
            }}
            selected={selectedIds}
            visible={visibleItems}
            deviceId={device.id}
          />
        )}
        {view === "settings" ? (
          <SettingsPage
            shutdown={shutdown}
            theme={theme}
            setTheme={setTheme}
            tileSize={tileSize}
            setTileSize={setTileSize}
          />
        ) : view === "wifi" ? (
          <WifiUpload />
        ) : view === "activity" ? (
          <TransferCenter
            go={go}
            refresh={() => device && loadImportIndex(device.id)}
          />
        ) : !connected || loadError ? (
          <EmptyState
            device={device}
            pairing={pairing}
            onPair={pair}
            error={loadError || deviceError}
          />
        ) : loading ? (
          <SkeletonGrid />
        ) : view === "device" ? (
          <Insights {...{ items, counts, newCount, go }} pair={setPair} />
        ) : view === "albums" ? (
          <Albums
            deviceId={device.id}
            albums={albums}
            open={(folder) => {
              go("library");
              setAlbum(folder);
            }}
          />
        ) : visibleItems.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center px-8 text-center">
            <Images
              size={44}
              strokeWidth={1.3}
              className="mb-4 text-neutral-300 dark:text-neutral-600"
            />
            <h3 className="text-[20px] font-bold tracking-tight">
              Nothing here
            </h3>
            <p className="mt-1.5 max-w-sm text-[14.5px] text-neutral-500">
              {query
                ? `No filenames match “${query}”.`
                : newOnly
                  ? "Everything here has already been imported. Turn off New only to see it all."
                  : mediaFilter === "screenshots"
                    ? "No screenshots in this view."
                    : "No items in this view. iCloud-only photos appear after they download to the iPhone."}
            </p>
          </div>
        ) : (
          <VirtualGrid
            deviceId={device.id}
            groups={groups}
            tileSize={tileSize}
            onOpen={openItem}
            resetKey={`${view}-${album || ""}-${query}-${mediaFilter}-${newOnly}`}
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
          className="glass bar-rise fixed bottom-6 left-[calc(50%+132px)] z-40 flex -translate-x-1/2 items-center gap-4 rounded-full py-2.5 pr-2.5 pl-6"
          role="region"
          aria-label="Selection actions"
        >
          <Collections {...bookProps} selection={selectedItems} />
          <button className="send-action" onClick={() => send(selectedItems)}>
            Send to phone
          </button>
          {selectedItems.length === 2 && (
            <button onClick={() => setCompare(true)}>Compare</button>
          )}
          <p className="text-[14.5px] font-semibold whitespace-nowrap tabular-nums">
            {selectedItems.length.toLocaleString()} selected
            <span className="ml-2 font-medium text-neutral-500 dark:text-neutral-400">
              {formatBytes(selectedBytes)}
            </span>
          </p>
          <button
            type="button"
            onClick={() => {
              setSelectedIds(new Set());
              tell("Selection cleared", "selection", () => {
                const s = currentState.current;
                if (
                  !s.selectionMode ||
                  s.key !== key ||
                  s.view !== view ||
                  s.selectedIds.size
                )
                  throw new Error("Selection changed. Undo unavailable.");
                setSelectedIds(selectedIds);
              });
            }}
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

      {showOnboarding && (
        <div
          className="fade-in fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-5 backdrop-blur-md"
          role="dialog"
          aria-modal="true"
          aria-label="Welcome to PhoneSync"
        >
          <div className="glass rise-in w-full max-w-lg rounded-[32px] p-8">
            <h2 className="text-[26px] font-bold tracking-tight">
              Welcome to Phone<span className="text-[#0a84ff]">Sync</span>
            </h2>
            <p className="mt-1.5 text-[14.5px] text-neutral-500 dark:text-neutral-400">
              Your iPhone photos, on this computer. Nothing leaves your devices.
            </p>
            <ol className="mt-6 space-y-4">
              {[
                [
                  "1",
                  "Plug in your iPhone",
                  "Install Apple Devices on Windows. Use a USB cable, unlock the phone, tap Trust. Local DCIM files appear in the grid. iCloud-only items may be unavailable.",
                ],
                [
                  "2",
                  "Browse and select",
                  "Click any photo to preview. Select mode lets you tap, shift-click or drag to choose many.",
                ],
                [
                  "3",
                  "Save your way",
                  "Check your save folder in Settings. For Wi-Fi Upload, allow local network access on a trusted private network and scan the QR code.",
                ],
              ].map(([num, head, body]) => (
                <li key={num} className="flex gap-3.5">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#0a84ff] text-[14px] font-bold text-white shadow-[0_6px_18px_rgba(10,132,255,0.45)]">
                    {num}
                  </span>
                  <span>
                    <span className="block text-[15px] font-semibold">
                      {head}
                    </span>
                    <span className="block text-[13.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
                      {body}
                    </span>
                  </span>
                </li>
              ))}
            </ol>
            <button
              type="button"
              onClick={() => {
                localStorage.setItem("phonesync-onboarded", "1");
                setShowOnboarding(false);
              }}
              className="spring mt-7 w-full rounded-full bg-[#0a84ff] py-3.5 text-[16px] font-semibold text-white shadow-[0_12px_32px_rgba(10,132,255,0.45)] hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff]"
            >
              Get started
            </button>
          </div>
        </div>
      )}

      {sharing && device && (
        <SendDialog device={device} items={sharing} close={() => send(null)} />
      )}
      {(compare || pairItems) && device && (
        <Compare
          items={pairItems || selectedItems}
          signals={signals}
          deviceId={device.id}
          close={() => {
            setCompare(false);
            setPair(null);
          }}
        />
      )}
      {previewIndex !== null && device && !saveItems && !sharing && (
        <Preview
          books={books}
          change={change}
          imported={importedKeys}
          remember={(id, data) => setMetadata((m) => ({ ...m, [id]: data }))}
          deviceId={device.id}
          items={visibleItems}
          index={previewIndex}
          onClose={() => setPreviewIndex(null)}
          onNavigate={setPreviewIndex}
          onSend={(item) => send([item])}
          onSave={(item) => setSaveItems([item])}
        />
      )}

      {saveItems && device && (
        <SaveDialog
          deviceId={device.id}
          items={saveItems}
          onClose={() => setSaveItems(null)}
          onDone={(job) => {
            exitSelection();
            setReview(false);
            if (device) {
              loadImportIndex(device.id);
              if (job.deleted) {
                setPreviewIndex(null);
                loadPhotos(device.id, true);
              }
            }
          }}
        />
      )}
    </div>
  );
}
