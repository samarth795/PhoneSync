import { post, tell } from "../actions";
import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Copy,
  ExternalLink,
  FolderOpen,
  Info,
  Keyboard,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { api, copyText, formatBytes } from "../lib.js";
import { Collapsible } from "./Advanced.jsx";
import { CoffeeButton } from "./CoffeeModal.jsx";

function Segmented({ label, value, options, onChange }) {
  return (
    <div>
      <p className="mb-1.5 text-[13px] font-semibold">{label}</p>
      <div
        className="flex rounded-full bg-black/[0.06] p-1 dark:bg-white/[0.09]"
        role="group"
        aria-label={label}
      >
        {options.map(([optionValue, optionLabel]) => (
          <button
            key={optionValue}
            type="button"
            onClick={() => onChange(optionValue)}
            aria-pressed={value === optionValue}
            className={`flex-1 rounded-full px-2 py-2 text-[13.5px] font-semibold transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
              value === optionValue
                ? "bg-white text-neutral-900 shadow dark:bg-neutral-600 dark:text-white"
                : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
            }`}
          >
            {optionLabel}
          </button>
        ))}
      </div>
    </div>
  );
}

function describeValue(value) {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return value.toLocaleString();
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    if (!value.length) return "None";
    return value
      .map((entry) =>
        typeof entry === "object"
          ? [entry.name || entry.model || entry.id, entry.status]
              .filter(Boolean)
              .join(" · ")
          : String(entry),
      )
      .join(", ");
  }
  if (typeof value === "object") {
    const parts = Object.entries(value)
      .filter(([, v]) => v !== null && v !== undefined)
      .map(([k, v]) => `${k.replace(/_/g, " ")}: ${describeValue(v)}`);
    return parts.length ? parts.join(" · ") : "—";
  }
  return String(value);
}

function describeFreeSpace(value) {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return `${formatBytes(value)} free`;
  if (typeof value === "object") {
    const bytes =
      value.free_bytes ??
      value.free ??
      value.available_bytes ??
      value.available;
    if (typeof bytes === "number") {
      const total = value.total_bytes ?? value.total;
      return total
        ? `${formatBytes(bytes)} free of ${formatBytes(total)}`
        : `${formatBytes(bytes)} free`;
    }
  }
  return describeValue(value);
}

function DiagnosticsPanel() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [showLog, setShowLog] = useState(false);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      setData(await api("/api/diagnostics"));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  // Fetch lazily the first time the panel is expanded.
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const logText = data
    ? [
        "PhoneSync diagnostics",
        `App version: ${describeValue(data.app_version)}`,
        `OS: ${describeValue(data.os)}`,
        `Python: ${describeValue(data.python)}`,
        `Device states: ${data.devices?.map((d) => d.status).join(", ") || "none"}`,
        `USB: ${data.device_error?.message || "Scan completed"}`,
        `Library: ${describeValue(Object.values(data.library_counts || {}))}`,
        `Free space: ${describeFreeSpace(data.free_space)}`,
        "",
        "Recent log:",
        ...(Array.isArray(data.log_tail) ? data.log_tail : []),
      ].join("\n")
    : "";

  const copyLog = async () => {
    if (await copyText(logText)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } else {
      setShowLog(true);
      setError(
        "Copy failed — the log is shown below; select and copy it manually.",
      );
    }
  };

  const rows = data
    ? [
        ["App version", describeValue(data.app_version)],
        ["OS", describeValue(data.os)],
        ["Python", describeValue(data.python)],
        ["USB check", data.device_error?.message || "Scan completed"],
        [
          "Next step",
          data.device_error?.action ||
            (data.os.startsWith("Windows")
              ? "Install or open Apple Devices, unlock and tap Trust."
              : "Unlock the phone, tap Trust and reconnect."),
        ],
        ["Devices", data.devices?.map((d) => d.status).join(", ") || "None"],
        ["Library", describeValue(Object.values(data.library_counts || {}))],
        ["Free space", describeFreeSpace(data.free_space)],
      ]
    : [];

  return (
    <div>
      {loading && !data ? (
        <p className="flex items-center gap-2 text-[14px] text-neutral-500">
          <Loader2 size={16} className="animate-spin text-[#0a84ff]" /> Loading
          diagnostics…
        </p>
      ) : error && !data ? (
        <p role="alert" className="text-[13.5px] font-medium text-red-500">
          {error}
        </p>
      ) : data ? (
        <>
          <dl className="space-y-2.5 text-[14px]">
            {rows.map(([label, value]) => (
              <div
                key={label}
                className="flex items-start justify-between gap-4"
              >
                <dt className="shrink-0 text-neutral-500 dark:text-neutral-400">
                  {label}
                </dt>
                <dd className="text-right font-medium break-words">{value}</dd>
              </div>
            ))}
          </dl>
          {error && (
            <p
              role="alert"
              className="mt-3 text-[13px] font-medium text-amber-600 dark:text-amber-400"
            >
              {error}
            </p>
          )}
          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={copyLog}
              className="glass-chip flex items-center gap-1.5 rounded-full px-4 py-2 text-[13.5px] font-semibold"
            >
              {copied ? (
                <CheckCircle2 size={15} className="text-emerald-500" />
              ) : (
                <Copy size={15} />
              )}
              {copied ? "Copied" : "Copy diagnostic log"}
            </button>
            <button
              type="button"
              onClick={load}
              disabled={loading}
              className="glass-chip flex items-center gap-1.5 rounded-full px-4 py-2 text-[13.5px] font-semibold disabled:opacity-50"
            >
              <RefreshCw size={15} className={loading ? "animate-spin" : ""} />{" "}
              Refresh
            </button>
            {Array.isArray(data.log_tail) && data.log_tail.length > 0 && (
              <button
                type="button"
                onClick={() => setShowLog((v) => !v)}
                aria-expanded={showLog}
                className="glass-chip rounded-full px-4 py-2 text-[13.5px] font-semibold"
              >
                {showLog ? "Hide log" : "Show log"}
              </button>
            )}
          </div>
          {showLog && (
            <pre className="nice-scroll mt-3 max-h-56 overflow-auto rounded-[14px] bg-black/[0.05] p-3.5 font-mono text-[11.5px] leading-relaxed whitespace-pre-wrap select-text dark:bg-white/[0.06]">
              {logText}
            </pre>
          )}
        </>
      ) : null}
    </div>
  );
}

export default function SettingsPage({
  shutdown,
  theme,
  setTheme,
  tileSize,
  setTileSize,
}) {
  const [settings, setSettings] = useState(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(null);
  const [search, find] = useState("");
  useEffect(() => {
    api("/api/settings")
      .then((s) => {
        setSettings(s);
        if (s.theme) setTheme(s.theme);
        if (s.thumbnail_size) setTileSize(s.thumbnail_size);
      })
      .catch((err) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const update = async (patch) => {
    setError(null);
    setSettings((prev) => ({ ...prev, ...patch }));
    try {
      const next = await api("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      setSettings(next);
      const field = Object.keys(patch)[0];
      if (
        [
          "theme",
          "structure",
          "format",
          "skip_existing",
          "live_photo",
          "auto_shutdown",
        ].includes(field) &&
        settings[field] !== next[field]
      ) {
        const before = settings[field];
        tell("Preference saved", "settings", async () => {
          const current = await api("/api/settings");
          if (current[field] !== next[field])
            throw new Error("Preference changed again.");
          const restored = await api(
            "/api/settings",
            post({ [field]: before }),
          );
          if (restored[field] !== before)
            throw new Error("Could not restore preference.");
          setSettings(restored);
          if (field === "theme") setTheme(before);
        });
      }
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } catch (err) {
      setSettings(settings);
      setError(err.message);
    }
  };

  const browse = async () => {
    try {
      const result = await api("/api/pick-folder", { method: "POST" });
      if (result.path) update({ destination: result.path });
    } catch {
      /* typed path still works */
    }
  };

  if (!settings) {
    return (
      <div className="flex flex-1 items-center justify-center gap-2 text-neutral-500">
        <Loader2 className="animate-spin text-[#0a84ff]" size={20} /> Loading
        settings…
      </div>
    );
  }

  return (
    <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
      <div className="mx-auto max-w-2xl space-y-6">
        <input
          type="search"
          className="settings-search"
          aria-label="Search settings"
          placeholder="Search settings"
          value={search}
          onChange={(e) => find(e.target.value)}
        />
        {error && (
          <p
            role="alert"
            className="mt-3 text-[13.5px] font-medium text-red-500"
          >
            {error}
          </p>
        )}

        <section
          className="glass rounded-[28px] p-7"
          hidden={
            !"turn off automatically when i close phonesync shutdown idle".includes(
              search.trim().toLowerCase(),
            )
          }
        >
          <h3 className="text-lg font-bold">Shutdown</h3>
          <label className="mt-4 flex items-center gap-3 font-semibold">
            <input
              type="checkbox"
              className="size-5 shrink-0"
              checked={settings.auto_shutdown}
              onChange={(e) => update({ auto_shutdown: e.target.checked })}
            />
            Turn off automatically when I close PhoneSync
          </label>
          <p className="mt-2 mb-4 text-sm">
            PhoneSync stops about two minutes after the last desktop tab closes.
            An active Wi-Fi session or transfer keeps it running. If you disable
            this, use Turn off PhoneSync to stop the server.
          </p>
          <button className="power" onClick={shutdown}>
            Turn off PhoneSync
          </button>
        </section>
        <section
          hidden={
            !"saving defaults destination folder path format jpg original live photo skip template".includes(
              search.trim().toLowerCase(),
            )
          }
          className="glass rise-in rounded-[28px] p-7"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-[18px] font-bold tracking-tight">
              Saving defaults
            </h3>
            {saved && (
              <span className="flex items-center gap-1 text-[13px] font-semibold text-emerald-500">
                <CheckCircle2 size={15} /> Saved
              </span>
            )}
          </div>
          <label
            htmlFor="settings-destination"
            className="mt-5 mb-1.5 block text-[13px] font-semibold"
          >
            Default save folder
          </label>
          <div className="flex gap-2">
            <input
              id="settings-destination"
              title={settings.destination}
              value={settings.destination}
              onChange={(e) =>
                setSettings({ ...settings, destination: e.target.value })
              }
              onBlur={(e) => update({ destination: e.target.value.trim() })}
              className="min-w-0 flex-1 rounded-[14px] border border-black/10 bg-white/60 px-3.5 py-2.5 text-[14px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:border-white/15 dark:bg-white/[0.07]"
            />
            <button
              type="button"
              onClick={browse}
              className="glass-chip flex items-center gap-1.5 rounded-[14px] px-4 text-[13.5px] font-semibold"
            >
              <FolderOpen size={16} /> Change folder
            </button>
          </div>

          <p className="path">{settings.destination}</p>
          <div className="mt-6 grid gap-5 sm:grid-cols-2">
            <Segmented
              label="Folder structure"
              value={settings.structure}
              options={[
                ["flat", "One folder"],
                ["year_month", "Year / Month"],
              ]}
              onChange={(v) => update({ structure: v })}
            />
            <Segmented
              label="Photo format"
              value={settings.format}
              options={[
                ["original", "Original"],
                ["jpg", "JPG"],
                ["both", "Both"],
              ]}
              onChange={(v) => update({ format: v })}
            />
            <Segmented
              label="Live Photos"
              value={settings.live_photo}
              options={[
                ["both", "Still + video"],
                ["still", "Still"],
                ["video", "Video"],
              ]}
              onChange={(v) => update({ live_photo: v })}
            />
            <div>
              <p className="mb-1.5 text-[13px] font-semibold">
                Skip already-saved
              </p>
              <button
                type="button"
                role="switch"
                aria-checked={settings.skip_existing}
                onClick={() =>
                  update({ skip_existing: !settings.skip_existing })
                }
                className={`relative h-8 w-14 rounded-full transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                  settings.skip_existing
                    ? "bg-[#30d158]"
                    : "bg-neutral-300 dark:bg-neutral-600"
                }`}
              >
                <span
                  className={`absolute top-1 h-6 w-6 rounded-full bg-white shadow transition-all ${
                    settings.skip_existing ? "left-7" : "left-1"
                  }`}
                />
              </button>
              <p className="mt-1.5 text-[12.5px] text-neutral-500">
                Files with the same name and size are not copied twice.
              </p>
            </div>
          </div>
        </section>

        <section
          hidden={
            !"appearance dark light auto theme thumbnail".includes(
              search.trim().toLowerCase(),
            )
          }
          className="glass rise-in rounded-[28px] p-7"
        >
          <h3 className="text-[18px] font-bold tracking-tight">Appearance</h3>
          <div className="mt-4">
            <Segmented
              label="Theme"
              value={theme}
              options={[
                ["auto", "Auto"],
                ["light", "Light"],
                ["dark", "Dark"],
              ]}
              onChange={(v) => {
                setTheme(v);
                update({ theme: v });
              }}
            />
          </div>
          <label
            htmlFor="settings-thumb-size"
            className="mt-6 mb-1.5 block text-[13px] font-semibold"
          >
            Thumbnail size · {tileSize}px
          </label>
          <input
            id="settings-thumb-size"
            type="range"
            min="104"
            max="264"
            step="8"
            value={tileSize}
            onChange={(e) => setTileSize(Number(e.target.value))}
            onMouseUp={(e) =>
              update({ thumbnail_size: Number(e.target.value) })
            }
            onTouchEnd={(e) =>
              update({ thumbnail_size: Number(e.target.value) })
            }
            className="w-full accent-[#0a84ff]"
          />
        </section>

        <section
          hidden={
            !"diagnostics log support".includes(search.trim().toLowerCase())
          }
          className="glass rise-in rounded-[28px] p-7"
        >
          <h3 className="flex items-center gap-2 text-[18px] font-bold tracking-tight">
            <Activity size={20} className="text-[#0a84ff]" /> Diagnostics
          </h3>
          <p className="mt-1.5 mb-4 text-[13.5px] text-neutral-500 dark:text-neutral-400">
            For troubleshooting — copy the log and paste it wherever you are
            asking for help. It stays on this computer until you share it.
          </p>
          <Collapsible
            title="Show diagnostics"
            hint="Version, device, library and recent log"
          >
            <DiagnosticsPanel />
          </Collapsible>
        </section>

        <section
          hidden={
            !"about version updates coffee".includes(
              search.trim().toLowerCase(),
            )
          }
          className="glass rise-in rounded-[28px] p-7"
        >
          <h3 className="flex items-center gap-2 text-[18px] font-bold tracking-tight">
            <Info size={20} className="text-[#0a84ff]" /> About
          </h3>
          <dl className="mt-4 space-y-2.5 text-[14px]">
            <div className="flex items-center justify-between gap-4">
              <dt className="text-neutral-500 dark:text-neutral-400">App</dt>
              <dd className="font-semibold">
                Phone<span className="text-[#0a84ff]">Sync</span> v1.1.1
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-neutral-500 dark:text-neutral-400">Credit</dt>
              <dd className="font-semibold">Developed by Samarth Kapadia</dd>
            </div>
            <div className="flex items-center justify-between gap-4">
              <dt className="text-neutral-500 dark:text-neutral-400">
                Website
              </dt>
              <dd>
                <a
                  href="https://getphonesync.pages.dev"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 font-semibold text-[#0a84ff] hover:underline"
                >
                  getphonesync.pages.dev <ExternalLink size={14} />
                </a>
              </dd>
            </div>
          </dl>
          <p className="mt-4 text-[13.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
            Local-first: your photos move between your iPhone and this computer
            only — no cloud, no account. If PhoneSync saved you time, a coffee
            is a lovely thank-you.
          </p>
          <CoffeeButton className="mt-4" />
        </section>

        <section
          hidden={!"keyboard shortcuts".includes(search.trim().toLowerCase())}
          className="glass rise-in rounded-[28px] p-7"
        >
          <h3 className="flex items-center gap-2 text-[18px] font-bold tracking-tight">
            <Keyboard size={20} className="text-[#0a84ff]" /> Keyboard shortcuts
          </h3>
          <dl className="mt-4 grid gap-x-8 gap-y-2.5 text-[14px] sm:grid-cols-2">
            {[
              ["← →", "Previous / next in preview"],
              ["Esc", "Close preview or exit selection"],
              ["S", "Toggle selection mode"],
              ["Ctrl/⌘ + A", "Select all (in selection mode)"],
              ["Shift + click", "Select a range"],
              ["?", "This help (opens Settings)"],
            ].map(([keys, what]) => (
              <div
                key={keys}
                className="flex items-center justify-between gap-4"
              >
                <dt>
                  <kbd className="rounded-[8px] bg-black/[0.06] px-2 py-1 font-mono text-[12.5px] font-semibold dark:bg-white/[0.1]">
                    {keys}
                  </kbd>
                </dt>
                <dd className="text-right text-neutral-500 dark:text-neutral-400">
                  {what}
                </dd>
              </div>
            ))}
          </dl>
          <p className="mt-6 text-[13.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
            Android support is planned behind the same interface; today
            PhoneSync is iPhone-first. “Delete from iPhone after saving” is
            never remembered — it must be chosen explicitly on every save.
          </p>
        </section>
      </div>
    </div>
  );
}
