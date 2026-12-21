import { useCallback, useEffect, useRef, useState } from "react";
import QRCode from "qrcode";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  FolderOpen,
  Loader2,
  ShieldCheck,
  Smartphone,
  Square,
  Wifi,
} from "lucide-react";
import {
  DEFAULT_TEMPLATE,
  api,
  formatBytes,
  loadTemplate,
  useTransferRate,
} from "../lib.js";
import { Collapsible, TemplateField } from "./Advanced.jsx";
import SharePanel from "./SharePanel.jsx";

const OPTIONS_KEY = "phonesync-wifi-options";
const DEFAULT_OPTIONS = {
  format: "original",
  size: "original",
  structure: "flat",
  naming: "keep",
};
const VALID = {
  format: ["original", "jpg", "both"],
  size: ["original", "large", "medium"],
  structure: ["flat", "year_month"],
  naming: ["keep", "datetime"],
};
const LABELS = {
  format: { original: "Original", jpg: "JPG", both: "Original + JPG" },
  size: {
    original: "Original size",
    large: "Large (2048px)",
    medium: "Medium (1024px)",
  },
  structure: { flat: "One folder", year_month: "Year / Month folders" },
  naming: { keep: "Keep name", datetime: "Date-time name" },
};

function sanitizeOptions(raw) {
  const next = { ...DEFAULT_OPTIONS };
  if (raw && typeof raw === "object") {
    for (const key of Object.keys(DEFAULT_OPTIONS)) {
      if (VALID[key].includes(raw[key])) next[key] = raw[key];
    }
  }
  return next;
}

function loadOptions() {
  try {
    return sanitizeOptions(JSON.parse(localStorage.getItem(OPTIONS_KEY)));
  } catch {
    return { ...DEFAULT_OPTIONS };
  }
}

function Segmented({
  label,
  value,
  onChange,
  options,
  disabled = false,
  hint,
}) {
  return (
    <div className={disabled ? "opacity-50" : ""}>
      <p className="mb-1.5 text-[13px] font-semibold text-neutral-700 dark:text-neutral-200">
        {label}
      </p>
      <div
        className="flex rounded-full bg-black/[0.06] p-1 dark:bg-white/[0.09]"
        role="group"
        aria-label={label}
      >
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            disabled={disabled}
            onClick={() => onChange(option.value)}
            aria-pressed={value === option.value}
            className={`flex-1 rounded-full px-2 py-1.5 text-[13.5px] font-semibold whitespace-nowrap transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:cursor-not-allowed ${
              value === option.value
                ? "bg-white text-neutral-900 shadow dark:bg-neutral-700 dark:text-white"
                : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>
      {hint && (
        <p className="mt-1.5 text-[12.5px] leading-snug text-neutral-500 dark:text-neutral-400">
          {hint}
        </p>
      )}
    </div>
  );
}

function useCountdown(expiresAt) {
  const [left, setLeft] = useState(null);
  useEffect(() => {
    if (!expiresAt) return;
    const tick = () => setLeft(Math.max(0, new Date(expiresAt) - Date.now()));
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [expiresAt]);
  if (left === null) return "";
  const mins = Math.floor(left / 60000);
  const secs = Math.floor((left % 60000) / 1000);
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

export default function WifiUpload() {
  const [feedback, notify] = useState("");
  const [destination, setDestination] = useState("");
  const [recentDestinations, setRecentDestinations] = useState([]);
  const [options, setOptions] = useState(loadOptions);
  const [template, setTemplate] = useState(loadTemplate);
  const [session, setSession] = useState(null);
  const [qr, setQr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const countdown = useCountdown(session?.expires_at);
  const pollRef = useRef(null);

  const setOption = (key, value) => {
    setOptions((prev) => {
      const next = { ...prev, [key]: value };
      try {
        localStorage.setItem(OPTIONS_KEY, JSON.stringify(next));
      } catch {
        /* persistence is best-effort */
      }
      return next;
    });
  };

  useEffect(() => {
    api("/api/settings")
      .then((s) => {
        if (s.destination) setDestination(s.destination);
        const recents = Array.isArray(s.recent_destinations)
          ? s.recent_destinations
              .map((entry) =>
                typeof entry === "string"
                  ? entry
                  : entry?.path || entry?.destination,
              )
              .filter(Boolean)
          : [];
        setRecentDestinations([...new Set(recents)]);
      })
      .catch(() => {});
    api("/api/upload-session")
      .then((s) => {
        if (s.active) setSession(s);
      })
      .catch(() => {});
  }, []);

  // If a session is already running (e.g. page reloaded), reflect the
  // options it was started with in the (disabled) controls.
  useEffect(() => {
    const sessionOptions = session?.options;
    if (!session?.active || !sessionOptions) return;
    setOptions((prev) => {
      const next = sanitizeOptions({ ...prev, ...sessionOptions });
      return JSON.stringify(next) === JSON.stringify(prev) ? prev : next;
    });
    const sessionTemplate =
      sessionOptions.template || sessionOptions.filename_template;
    if (sessionTemplate) setTemplate(sessionTemplate);
  }, [session?.active, session?.options]);

  useEffect(() => {
    if (!session?.url) {
      setQr(null);
      return;
    }
    QRCode.toDataURL(session.url, {
      width: 560,
      margin: 2,
      color: { dark: "#10131c", light: "#ffffff" },
    })
      .then(setQr)
      .catch(() => setQr(null));
  }, [session?.url]);

  const refresh = useCallback(async () => {
    try {
      const s = await api("/api/upload-session");
      setSession(s.active || s.received_count ? s : null);
    } catch {
      /* keep last state */
    }
  }, []);

  useEffect(() => {
    if (!session?.active) return;
    pollRef.current = setInterval(refresh, 2000);
    return () => clearInterval(pollRef.current);
  }, [session?.active, refresh]);

  const start = async () => {
    setBusy(true);
    notify("");
    setError(null);
    try {
      const s = await api("/api/upload-session", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          destination: destination.trim() || null,
          format: options.format,
          // Size only applies to JPG copies; never resize originals.
          size: options.format === "original" ? "original" : options.size,
          structure: options.structure,
          naming: options.naming,
          template: template.trim() || DEFAULT_TEMPLATE,
          filename_template: template.trim() || DEFAULT_TEMPLATE,
          options: {
            format: options.format,
            size: options.format === "original" ? "original" : options.size,
            structure: options.structure,
            naming: options.naming,
            template: template.trim() || DEFAULT_TEMPLATE,
            filename_template: template.trim() || DEFAULT_TEMPLATE,
          },
        }),
      });
      setSession(s);
      if (s.destination) {
        setDestination(s.destination);
        setRecentDestinations((prev) => [
          s.destination,
          ...prev.filter((path) => path !== s.destination),
        ]);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const stop = async () => {
    setBusy(true);
    try {
      await api("/api/upload-session", { method: "DELETE" });
      setSession((prev) =>
        prev ? { ...prev, active: false, url: null } : null,
      );
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const folder = session?.active ? session.destination : destination;
  const browse = async () => {
    notify("");
    setError(null);
    try {
      const result = await api("/api/pick-folder", { method: "POST" });
      if (result.path) {
        setDestination(result.path);
        notify("Folder selected. Start sharing to remember it.");
      }
    } catch (err) {
      setError(err.message);
    }
  };

  const openFolder = async () => {
    notify("");
    const path = folder?.trim();
    if (!path) {
      setError(
        "Choose a destination folder first, then Open folder will show it.",
      );
      return;
    }
    setError(null);
    try {
      await api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path }),
      });
      notify("Folder opened.");
    } catch (err) {
      setError(err.message);
    }
  };

  const copyUrl = async () => {
    if (!session?.url) return;
    await navigator.clipboard.writeText(session.url).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1600);
  };

  const received = session?.received || [];
  const activeOptions = sanitizeOptions({
    ...options,
    ...(session?.options || {}),
    // Tolerate flat fields if the backend ever returns them that way.
    ...(session?.format ? { format: session.format } : {}),
    ...(session?.size ? { size: session.size } : {}),
    ...(session?.structure ? { structure: session.structure } : {}),
    ...(session?.naming ? { naming: session.naming } : {}),
  });
  const summaryParts = [
    LABELS.format[activeOptions.format],
    activeOptions.format !== "original" && LABELS.size[activeOptions.size],
    LABELS.structure[activeOptions.structure],
    LABELS.naming[activeOptions.naming],
    template.trim() && template.trim() !== DEFAULT_TEMPLATE
      ? `names: ${template.trim()}`
      : null,
  ].filter(Boolean);

  const { rateLabel: receivedRate } = useTransferRate(
    session?.received_bytes || 0,
    0,
    Boolean(session?.active),
  );

  return (
    <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
      <div className="mx-auto grid max-w-5xl gap-6 lg:grid-cols-[1.05fr_0.95fr]">
        <section className="glass rise-in rounded-[28px] p-7">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 items-center justify-center rounded-[16px] bg-[#0a84ff]/15 text-[#0a84ff]">
              <Wifi size={24} />
            </div>
            <div>
              <h3 className="text-[20px] font-bold tracking-tight">
                Wi-Fi Upload
              </h3>
              <p className="text-[13.5px] text-neutral-500 dark:text-neutral-400">
                No cable — send photos from your iPhone over your Wi-Fi.
              </p>
            </div>
          </div>

          <label
            htmlFor="wifi-destination"
            className="mt-6 mb-1.5 block text-[13px] font-semibold"
          >
            Save received photos to
          </label>
          <div className="folder-actions">
            <input
              id="wifi-destination"
              title={folder}
              value={folder || ""}
              onChange={(e) => {
                notify("");
                setDestination(e.target.value);
              }}
              disabled={session?.active}
              className="min-w-0 flex-1 rounded-[14px] border border-black/10 bg-white/60 px-3.5 py-2.5 text-[14px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 disabled:opacity-60 dark:border-white/15 dark:bg-white/[0.07]"
            />
            <button
              type="button"
              onClick={browse}
              disabled={session?.active}
              className="glass-chip flex items-center gap-1.5 rounded-[14px] px-4 text-[13.5px] font-semibold disabled:opacity-50"
            >
              <FolderOpen size={16} /> Change folder
            </button>
            <button
              type="button"
              onClick={openFolder}
              className="glass-chip flex items-center gap-1.5 rounded-[14px] px-4 text-[13.5px] font-semibold text-[#0a84ff]"
            >
              <FolderOpen size={16} /> Open folder
            </button>
          </div>

          <p className="path font-semibold" title={folder}>
            {folder}
          </p>
          {session?.active && (
            <small>End this session to change the folder.</small>
          )}
          <p role="status" className="text-sm">
            {feedback}
          </p>
          {error && (
            <p
              role="alert"
              className="mt-4 rounded-[14px] bg-red-500/12 px-4 py-3 text-[13.5px] font-medium text-red-600 dark:text-red-400"
            >
              {error}
            </p>
          )}

          {recentDestinations.length > 0 && (
            <div className="mt-2.5 flex items-center gap-2">
              <label
                htmlFor="wifi-recent-destinations"
                className="shrink-0 text-[12.5px] font-medium text-neutral-500 dark:text-neutral-400"
              >
                Recent folders
              </label>
              <select
                id="wifi-recent-destinations"
                value={
                  recentDestinations.includes(destination) ? destination : ""
                }
                onChange={(e) =>
                  e.target.value && setDestination(e.target.value)
                }
                disabled={session?.active}
                className="min-w-0 flex-1 truncate rounded-full bg-black/[0.05] px-3 py-1.5 text-[13px] font-medium outline-none focus:ring-2 focus:ring-[#0a84ff] disabled:opacity-50 dark:bg-white/[0.09] dark:[&>option]:text-black"
              >
                <option value="">Choose a recent folder…</option>
                {recentDestinations.map((path) => (
                  <option key={path} value={path}>
                    {path}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="mt-6 space-y-4">
            <Segmented
              label="Format"
              value={options.format}
              onChange={(v) => setOption("format", v)}
              disabled={session?.active}
              options={[
                { value: "original", label: "Original" },
                { value: "jpg", label: "JPG" },
                { value: "both", label: "Both" },
              ]}
              hint={
                options.format === "original"
                  ? "Files arrive exactly as they are on the iPhone (HEIC stays HEIC)."
                  : options.format === "jpg"
                    ? "HEIC converts to JPG that opens everywhere. Videos stay original."
                    : "Saves the original and a JPG copy side by side."
              }
            />
            <Segmented
              label="Size"
              value={options.size}
              onChange={(v) => setOption("size", v)}
              disabled={session?.active || options.format === "original"}
              options={[
                { value: "original", label: "Original" },
                { value: "large", label: "Large 2048" },
                { value: "medium", label: "Medium 1024" },
              ]}
              hint={
                options.format === "original"
                  ? "Size applies to JPG copies — switch Format to JPG or Both to resize."
                  : "Longest side of the JPG copy, in pixels. Smaller = faster to share."
              }
            />
            <div className="grid gap-4 sm:grid-cols-2">
              <Segmented
                label="Structure"
                value={options.structure}
                onChange={(v) => setOption("structure", v)}
                disabled={session?.active}
                options={[
                  { value: "flat", label: "Flat" },
                  { value: "year_month", label: "Year-Month" },
                ]}
              />
              <Segmented
                label="Naming"
                value={options.naming}
                onChange={(v) => setOption("naming", v)}
                disabled={session?.active}
                options={[
                  { value: "keep", label: "Keep name" },
                  { value: "datetime", label: "Date-time" },
                ]}
              />
            </div>
          </div>

          <div className="mt-4">
            <Collapsible
              title="Advanced"
              hint={
                template.trim() && template.trim() !== DEFAULT_TEMPLATE
                  ? `Filenames: ${template.trim()}`
                  : "Filename template"
              }
              defaultOpen={Boolean(
                template.trim() && template.trim() !== DEFAULT_TEMPLATE,
              )}
            >
              <TemplateField
                value={template}
                onChange={setTemplate}
                disabled={session?.active}
                id="wifi-filename-template"
              />
              {session?.active && (
                <p className="mt-2 text-[12.5px] text-neutral-500 dark:text-neutral-400">
                  Locked for this session — stop it to change the template.
                </p>
              )}
            </Collapsible>
          </div>

          {session?.active && (
            <p
              className="mt-5 rounded-[14px] bg-[#0a84ff]/10 px-4 py-3 text-[13.5px] font-medium text-neutral-700 dark:text-neutral-200"
              aria-live="polite"
            >
              This session saves as: <strong>{summaryParts.join(" · ")}</strong>
              {(session.destination || destination) && (
                <>
                  <br />
                  <span className="text-neutral-500 dark:text-neutral-400">
                    into {session.destination || destination}
                  </span>
                </>
              )}
            </p>
          )}

          {session?.warning && (
            <p
              role="alert"
              className="mt-4 flex items-start gap-2 rounded-[14px] bg-amber-500/12 px-4 py-3 text-[13.5px] font-medium text-amber-700 dark:text-amber-300"
            >
              <AlertTriangle size={16} className="mt-0.5 shrink-0" />
              {session.warning}
            </p>
          )}

          {!session?.active ? (
            <button
              type="button"
              onClick={start}
              disabled={busy}
              className="spring mt-6 flex w-full items-center justify-center gap-2 rounded-full bg-[#0a84ff] py-3.5 text-[16px] font-semibold text-white shadow-[0_12px_32px_rgba(10,132,255,0.45)] hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-60"
            >
              {busy ? (
                <Loader2 size={18} className="animate-spin" />
              ) : (
                <Wifi size={18} />
              )}
              Start upload session
            </button>
          ) : (
            <button
              type="button"
              onClick={stop}
              disabled={busy}
              className="spring mt-6 flex w-full items-center justify-center gap-2 rounded-full bg-red-500/90 py-3.5 text-[16px] font-semibold text-white shadow-[0_12px_32px_rgba(255,59,48,0.4)] hover:bg-red-500 focus-visible:ring-2 focus-visible:ring-red-400 disabled:opacity-60"
            >
              <Square size={16} /> Stop session
            </button>
          )}

          <ul className="mt-6 space-y-2.5 text-[13.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
            <li className="flex gap-2">
              <ShieldCheck
                size={16}
                className="mt-0.5 shrink-0 text-emerald-500"
              />
              Only someone with this QR code or 6-digit code can upload, and
              only for 30 minutes. Your photo library is never exposed to the
              network.
            </li>
            <li className="flex gap-2">
              <Smartphone
                size={16}
                className="mt-0.5 shrink-0 text-[#0a84ff]"
              />
              iPhone and computer must be on the same Wi-Fi. Keep the phone
              awake while sending.
            </li>
            <li className="pl-6">
              First time, macOS may ask to allow incoming connections — click
              Allow. On Windows, allow PhoneSync/Python on{" "}
              <strong>private</strong> networks in the firewall prompt.
            </li>
          </ul>
        </section>

        <section className="glass rise-in flex flex-col items-center rounded-[28px] p-7 text-center">
          {session?.active ? (
            <>
              <p className="text-[15px] font-semibold">
                Scan with your iPhone camera
              </p>
              <div className="mt-4 rounded-[24px] bg-white p-3 shadow-[0_16px_44px_rgba(0,0,0,0.22)]">
                {qr ? (
                  <img
                    src={qr}
                    alt="QR code to open the Wi-Fi upload page"
                    className="h-60 w-60"
                  />
                ) : (
                  <div className="skeleton h-60 w-60 rounded-[16px]" />
                )}
              </div>
              <p className="mt-4 text-[13px] text-neutral-500 dark:text-neutral-400">
                or open this on your iPhone:
              </p>
              <button
                type="button"
                onClick={copyUrl}
                className="glass-chip mt-1.5 flex max-w-full items-center gap-2 rounded-full px-4 py-2 text-[13px] font-semibold"
              >
                <span className="truncate">{session.url}</span>
                {copied ? (
                  <CheckCircle2
                    size={15}
                    className="shrink-0 text-emerald-500"
                  />
                ) : (
                  <Copy size={15} className="shrink-0" />
                )}
              </button>
              <p className="mt-4 text-[14px]">
                Manual code:{" "}
                <span className="rounded-[10px] bg-black/[0.06] px-2.5 py-1 font-mono text-[18px] font-bold tracking-[0.2em] tabular-nums dark:bg-white/[0.1]">
                  {session.short_code}
                </span>
              </p>
              <p
                className="mt-3 text-[13px] font-medium text-neutral-500 tabular-nums"
                aria-live="polite"
              >
                Expires in {countdown}
              </p>
            </>
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center py-10">
              <div className="glass-soft flex h-24 w-24 items-center justify-center rounded-[28px]">
                <Wifi size={42} strokeWidth={1.4} className="text-[#0a84ff]" />
              </div>
              <p className="mt-5 max-w-[260px] text-[14.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
                Start a session and a QR code will appear here for your iPhone
                to scan.
              </p>
            </div>
          )}

          {received.length > 0 && (
            <div className="mt-6 w-full text-left">
              <p className="mb-2 flex items-center gap-2 text-[14px] font-semibold">
                <CheckCircle2 size={16} className="text-emerald-500" />
                Received {received.length} ·{" "}
                {formatBytes(session.received_bytes || 0)}
                {session.active && receivedRate && (
                  <span className="font-medium text-[#0a84ff] tabular-nums">
                    · {receivedRate}
                  </span>
                )}
              </p>
              <p className="mb-2 path text-[12.5px] text-neutral-500">
                Saved to {session.destination || destination}
              </p>
              <ul className="nice-scroll max-h-44 space-y-1 overflow-y-auto pr-1">
                {[...received].reverse().map((file, i) => (
                  <li
                    key={`${file.name}-${i}`}
                    className="flex items-center justify-between gap-3 rounded-[12px] bg-black/[0.04] px-3 py-2 text-[13px] dark:bg-white/[0.06]"
                  >
                    <span className="truncate font-medium">{file.name}</span>
                    <span className="shrink-0 text-neutral-500 tabular-nums">
                      {file.skipped ? "already had it" : formatBytes(file.size)}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
      {session?.active && (
        <div className="mx-auto max-w-5xl">
          <p role="status">
            {session.phone_active
              ? "Phone active in the last 15 seconds"
              : "Waiting for a phone"}
          </p>
          <SharePanel />
        </div>
      )}
    </div>
  );
}
