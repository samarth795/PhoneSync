import { useEffect, useState } from "react";
import { CheckCircle2, FolderOpen, Keyboard, Loader2 } from "lucide-react";
import { api } from "../lib.js";

function Segmented({ label, value, options, onChange }) {
  return (
    <div>
      <p className="mb-1.5 text-[13px] font-semibold">{label}</p>
      <div className="flex rounded-full bg-black/[0.06] p-1 dark:bg-white/[0.09]" role="group" aria-label={label}>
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

export default function SettingsPage({ theme, setTheme, tileSize, setTileSize }) {
  const [settings, setSettings] = useState(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState(null);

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
    setSettings((prev) => ({ ...prev, ...patch }));
    try {
      const next = await api("/api/settings", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      setSettings(next);
      setSaved(true);
      setTimeout(() => setSaved(false), 1500);
    } catch (err) {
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
        <Loader2 className="animate-spin text-[#0a84ff]" size={20} /> Loading settings…
      </div>
    );
  }

  return (
    <div className="nice-scroll min-h-0 flex-1 overflow-y-auto p-6">
      <div className="mx-auto max-w-2xl space-y-6">
        <section className="glass rise-in rounded-[28px] p-7">
          <div className="flex items-center justify-between">
            <h3 className="text-[18px] font-bold tracking-tight">Saving defaults</h3>
            {saved && (
              <span className="flex items-center gap-1 text-[13px] font-semibold text-emerald-500">
                <CheckCircle2 size={15} /> Saved
              </span>
            )}
          </div>
          {error && <p role="alert" className="mt-3 text-[13.5px] font-medium text-red-500">{error}</p>}

          <label htmlFor="settings-destination" className="mt-5 mb-1.5 block text-[13px] font-semibold">
            Default save folder
          </label>
          <div className="flex gap-2">
            <input
              id="settings-destination"
              value={settings.destination}
              onChange={(e) => setSettings({ ...settings, destination: e.target.value })}
              onBlur={(e) => update({ destination: e.target.value.trim() })}
              className="min-w-0 flex-1 rounded-[14px] border border-black/10 bg-white/60 px-3.5 py-2.5 text-[14px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:border-white/15 dark:bg-white/[0.07]"
            />
            <button type="button" onClick={browse} className="glass-chip flex items-center gap-1.5 rounded-[14px] px-4 text-[13.5px] font-semibold">
              <FolderOpen size={16} /> Browse
            </button>
          </div>

          <div className="mt-6 grid gap-5 sm:grid-cols-2">
            <Segmented
              label="Folder structure"
              value={settings.structure}
              options={[["flat", "One folder"], ["year_month", "Year / Month"]]}
              onChange={(v) => update({ structure: v })}
            />
            <Segmented
              label="Photo format"
              value={settings.format}
              options={[["original", "Original"], ["jpg", "JPG"], ["both", "Both"]]}
              onChange={(v) => update({ format: v })}
            />
            <Segmented
              label="Live Photos"
              value={settings.live_photo}
              options={[["both", "Still + video"], ["still", "Still"], ["video", "Video"]]}
              onChange={(v) => update({ live_photo: v })}
            />
            <div>
              <p className="mb-1.5 text-[13px] font-semibold">Skip already-saved</p>
              <button
                type="button"
                role="switch"
                aria-checked={settings.skip_existing}
                onClick={() => update({ skip_existing: !settings.skip_existing })}
                className={`relative h-8 w-14 rounded-full transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
                  settings.skip_existing ? "bg-[#30d158]" : "bg-neutral-300 dark:bg-neutral-600"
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

        <section className="glass rise-in rounded-[28px] p-7">
          <h3 className="text-[18px] font-bold tracking-tight">Appearance</h3>
          <div className="mt-4">
            <Segmented
              label="Theme"
              value={theme}
              options={[["auto", "Auto"], ["light", "Light"], ["dark", "Dark"]]}
              onChange={(v) => {
                setTheme(v);
                update({ theme: v });
              }}
            />
          </div>
          <label htmlFor="settings-thumb-size" className="mt-6 mb-1.5 block text-[13px] font-semibold">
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
            onMouseUp={(e) => update({ thumbnail_size: Number(e.target.value) })}
            onTouchEnd={(e) => update({ thumbnail_size: Number(e.target.value) })}
            className="w-full accent-[#0a84ff]"
          />
        </section>

        <section className="glass rise-in rounded-[28px] p-7">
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
              <div key={keys} className="flex items-center justify-between gap-4">
                <dt>
                  <kbd className="rounded-[8px] bg-black/[0.06] px-2 py-1 font-mono text-[12.5px] font-semibold dark:bg-white/[0.1]">
                    {keys}
                  </kbd>
                </dt>
                <dd className="text-right text-neutral-500 dark:text-neutral-400">{what}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-6 text-[13.5px] leading-relaxed text-neutral-500 dark:text-neutral-400">
            Android support is planned behind the same interface; today PhoneSync is
            iPhone-first. “Delete from iPhone after saving” is never remembered — it
            must be chosen explicitly on every save.
          </p>
        </section>
      </div>
    </div>
  );
}
