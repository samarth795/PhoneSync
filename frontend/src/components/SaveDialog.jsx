import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FolderOpen,
  Loader2,
  X,
} from "lucide-react";
import {
  DEFAULT_TEMPLATE,
  api,
  formatBytes,
  loadTemplate,
  useTransferRate,
} from "../lib.js";
import { Collapsible, TemplateField } from "./Advanced.jsx";

function Segmented({ label, value, onChange, options }) {
  return (
    <div>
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
            onClick={() => onChange(option.value)}
            aria-pressed={value === option.value}
            className={`flex-1 rounded-full px-2 py-1.5 text-[13.5px] font-semibold whitespace-nowrap transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
              value === option.value
                ? "bg-white text-neutral-900 shadow dark:bg-neutral-700 dark:text-white"
                : "text-neutral-500 hover:text-neutral-800 dark:hover:text-white"
            }`}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function Toggle({ label, description, checked, onChange, danger = false }) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative mt-0.5 h-[28px] w-[48px] shrink-0 rounded-full transition-colors duration-200 focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2 ${
          checked
            ? danger
              ? "bg-red-500"
              : "bg-[#0a84ff]"
            : "bg-neutral-300 dark:bg-neutral-600"
        }`}
      >
        <span
          className={`absolute top-[2px] h-6 w-6 rounded-full bg-white shadow transition-all duration-200 ${
            checked ? "left-[22px]" : "left-[2px]"
          }`}
        />
      </button>
      <span>
        <span className="block text-[14px] font-semibold">{label}</span>
        {description && (
          <span className="block text-[12.5px] leading-snug text-neutral-500 dark:text-neutral-400">
            {description}
          </span>
        )}
      </span>
    </label>
  );
}

import { read, write } from "../library";
export default function SaveDialog({ deviceId, items, onClose, onDone }) {
  const [phase, setPhase] = useState("options"); // options | running | done
  const [destination, setDestination] = useState("");
  const [structure, setStructure] = useState("flat");
  const [format, setFormat] = useState("original");
  const [livePhoto, setLivePhoto] = useState("both");
  const [skipExisting, setSkipExisting] = useState(true);
  const [template, setTemplate] = useState(loadTemplate);
  const [deleteAfter, setDeleteAfter] = useState(false);
  const [deleteConfirmed, setDeleteConfirmed] = useState(false);
  const [error, setError] = useState(null);
  const [pickerHint, setPickerHint] = useState(null);
  const [job, setJob] = useState(null);
  const [recent, setRecent] = useState([]);
  const pollRef = useRef(null);

  useEffect(() => {
    api("/api/settings")
      .then((settings) => {
        setRecent(settings.recent_destinations || []);
        setDestination(settings.destination);
        setStructure(settings.structure);
        setFormat(settings.format);
        setLivePhoto(settings.live_photo);
        setSkipExisting(settings.skip_existing);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape" && phase !== "running") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [phase, onClose]);

  useEffect(() => () => clearInterval(pollRef.current), []);

  const hasLive = items.some((i) => i.kind === "live_photo");
  const estimate = useMemo(() => {
    let total = 0;
    for (const item of items) {
      if (item.kind === "video") {
        total += item.size_bytes;
      } else if (item.kind === "live_photo") {
        if (livePhoto !== "video")
          total += item.size_bytes * (format === "both" ? 2 : 1);
        if (livePhoto !== "still") total += item.companion_size_bytes || 0;
      } else {
        total += item.size_bytes * (format === "both" ? 2 : 1);
      }
    }
    return total;
  }, [items, format, livePhoto]);

  const browse = async () => {
    setPickerHint(null);
    try {
      const result = await api("/api/pick-folder", { method: "POST" });
      if (result.path) setDestination(result.path);
    } catch (err) {
      setPickerHint(err.message);
    }
  };

  const [plan, preview] = useState(null);
  const [checking, check] = useState(false);
  const [page, move] = useState(0);
  const payload = useMemo(
    () => ({
      item_ids: items.map((i) => i.id),
      destination: destination.trim(),
      structure,
      format,
      live_photo: livePhoto,
      skip_existing: skipExisting,
      delete_after: deleteAfter,
      filename_template: template.trim() || DEFAULT_TEMPLATE,
    }),
    [
      items,
      destination,
      structure,
      format,
      livePhoto,
      skipExisting,
      deleteAfter,
      template,
    ],
  );
  useEffect(() => {
    preview(null);
    move(0);
    setDeleteConfirmed(false);
  }, [payload]);
  const rehearse = async () => {
    setError(null);
    check(true);
    try {
      const data = await api(
        "/api/devices/" + encodeURIComponent(deviceId) + "/rehearse",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
      );
      preview({ ...data, payload });
      move(0);
    } catch (e) {
      setError(e.message);
    } finally {
      check(false);
    }
  };
  const start = async () => {
    setError(null);
    if (!destination.trim()) {
      setError("Choose a destination folder first.");
      return;
    }
    if (deleteAfter && (!deleteConfirmed || plan?.payload !== payload)) {
      setError("Confirm the delete-from-iPhone warning below, or turn it off.");
      return;
    }
    try {
      const created = await api(
        `/api/devices/${encodeURIComponent(deviceId)}/save`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        },
      );
      const started = Date.now();
      setJob(created);
      setPhase("running");
      pollRef.current = setInterval(async () => {
        try {
          const progress = await api(`/api/save-jobs/${created.job_id}`);
          setJob(progress);
          if (progress.state !== "running") {
            clearInterval(pollRef.current);
            setPhase("done");
            setError(null);
            const key = "jobs:" + deviceId;
            const {
              job_id,
              saved,
              skipped,
              failed,
              failed_ids,
              bytes_done,
              destination,
              state,
            } = progress;
            write(
              key,
              [
                {
                  job_id,
                  saved,
                  skipped,
                  failed,
                  failed_ids,
                  bytes_done,
                  destination,
                  state,
                  finished: Date.now(),
                  seconds: Math.max(
                    1,
                    Math.round((Date.now() - started) / 1000),
                  ),
                },
                ...read(key, []).filter((j) => j.job_id !== job_id),
              ].slice(0, 20),
            );
            onDone?.(progress);
          }
        } catch {
          setError("Connection lost. Checking the job again…");
        }
      }, 400);
    } catch (err) {
      setError(err.message);
    }
  };

  const cancel = async () => {
    if (!job) return;
    try {
      setJob(
        await api(`/api/save-jobs/${job.job_id}/cancel`, { method: "POST" }),
      );
    } catch {
      /* polling will surface the final state */
    }
  };

  const openFolder = async () => {
    try {
      await api("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: job?.destination || destination }),
      });
    } catch (err) {
      setError(err.message);
    }
  };

  const { rateLabel, etaLabel } = useTransferRate(
    job?.bytes_done || 0,
    job?.bytes_total || 0,
    phase === "running",
  );

  const percent =
    job && job.bytes_total > 0
      ? Math.min(100, Math.round((job.bytes_done / job.bytes_total) * 100))
      : 0;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Save to this computer"
      className="fade-in fixed inset-0 z-[60] flex items-center justify-center bg-black/45 p-4 backdrop-blur-md"
      onClick={() => phase !== "running" && onClose()}
    >
      <div
        className="glass rise-in nice-scroll max-h-[92vh] w-full max-w-[540px] overflow-y-auto rounded-[28px] p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <header className="mb-5 flex items-start gap-3">
          <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[14px] bg-[#0a84ff]/12 text-[#0a84ff]">
            <Download size={21} />
          </div>
          <div className="min-w-0 flex-1">
            <h3 className="text-[19px] font-bold tracking-tight">
              {phase === "done"
                ? job?.state === "cancelled"
                  ? "Save cancelled"
                  : "Save complete"
                : `Save ${items.length.toLocaleString()} ${items.length === 1 ? "item" : "items"}`}
            </h3>
            <p className="text-[13px] text-neutral-500 dark:text-neutral-400">
              {phase === "options" &&
                `About ${formatBytes(estimate)} will be copied to this computer.`}
              {phase === "running" &&
                "Keep the iPhone plugged in and unlocked."}
              {phase === "done" && (
                <span className="path" title={job?.destination || destination}>
                  {job?.destination || destination}
                </span>
              )}
            </p>
          </div>
          {phase !== "running" && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-black/[0.1] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
            >
              <X size={16} />
            </button>
          )}
        </header>

        {phase === "options" && (
          <div className="space-y-5">
            <div>
              <label
                htmlFor="save-destination"
                className="mb-1.5 block text-[13px] font-semibold"
              >
                Destination folder
              </label>
              <div className="flex gap-2">
                <input
                  id="save-destination"
                  title={destination}
                  value={destination}
                  onChange={(e) => setDestination(e.target.value)}
                  placeholder="/Users/you/Pictures/PhoneSync"
                  className="min-w-0 flex-1 rounded-[12px] bg-black/[0.05] px-3.5 py-2.5 text-[14px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:bg-white/[0.08]"
                />
                <button
                  type="button"
                  onClick={browse}
                  className="flex shrink-0 items-center gap-1.5 rounded-[12px] bg-black/[0.05] px-4 py-2.5 text-[14px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09] dark:hover:bg-white/[0.14]"
                >
                  <FolderOpen size={16} /> Change folder
                </button>
              </div>
              <p className="path">{destination}</p>
              <div className="row">
                {recent.length > 0 && (
                  <select
                    aria-label="Recent destinations"
                    value=""
                    onChange={(e) => setDestination(e.target.value)}
                  >
                    <option value="" disabled>
                      Recent folders
                    </option>
                    {recent.map((d) => (
                      <option key={d}>{d}</option>
                    ))}
                  </select>
                )}
                <select
                  aria-label="Export preset"
                  value=""
                  onChange={(e) => {
                    setFormat(e.target.value === "jpg" ? "jpg" : "original");
                    setStructure(
                      e.target.value === "backup" ? "year_month" : "flat",
                    );
                    setLivePhoto(e.target.value === "jpg" ? "still" : "both");
                    setTemplate("{original}");
                    setDeleteAfter(false);
                    setDeleteConfirmed(false);
                  }}
                >
                  <option value="" disabled>
                    Export preset
                  </option>
                  <option value="original">Originals Archive</option>
                  <option value="jpg">JPG for Sharing</option>
                  <option value="backup">Year/Month Backup</option>
                </select>
              </div>
              {pickerHint && (
                <p className="mt-1.5 text-[12.5px] text-amber-600 dark:text-amber-400">
                  {pickerHint}
                </p>
              )}
            </div>

            <Segmented
              label="Folder structure"
              value={structure}
              onChange={setStructure}
              options={[
                { value: "flat", label: "One folder" },
                { value: "year_month", label: "Year / Month" },
              ]}
            />

            <div>
              <Segmented
                label="Photo format"
                value={format}
                onChange={setFormat}
                options={[
                  { value: "original", label: "Original" },
                  { value: "jpg", label: "JPG" },
                  { value: "both", label: "Both" },
                ]}
              />
              <p className="mt-1.5 text-[12.5px] leading-snug text-neutral-500 dark:text-neutral-400">
                {format === "original" &&
                  "HEIC stays HEIC — smallest files, best quality. Windows may need the HEIF extension to open them."}
                {format === "jpg" &&
                  "HEIC converts to full-resolution JPG (quality 92) that opens everywhere. Videos stay original."}
                {format === "both" &&
                  "Saves the original HEIC and a JPG copy side by side. Uses about twice the space."}
              </p>
            </div>

            {hasLive && (
              <Segmented
                label="Live Photos"
                value={livePhoto}
                onChange={setLivePhoto}
                options={[
                  { value: "both", label: "Still + video" },
                  { value: "still", label: "Still only" },
                  { value: "video", label: "Video only" },
                ]}
              />
            )}

            <Toggle
              label="Skip already saved"
              description="Files already in the folder with the same name and size are skipped instead of copied again."
              checked={skipExisting}
              onChange={setSkipExisting}
            />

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
                id="save-filename-template"
              />
            </Collapsible>

            <div
              className={
                deleteAfter ? "rounded-[16px] bg-red-500/[0.07] p-3.5" : ""
              }
            >
              <Toggle
                label="Delete from iPhone after saving"
                description="Off by default. Deleted files bypass Recently Deleted, and Photos may show ghosts until iOS re-indexes."
                checked={deleteAfter}
                onChange={(value) => {
                  setDeleteAfter(value);
                  if (!value) setDeleteConfirmed(false);
                }}
                danger
              />
              <div className="row mt-3">
                <button type="button" disabled={checking} onClick={rehearse}>
                  {checking ? "Checking…" : "Rehearse transfer"}
                </button>
                <button type="button" onClick={openFolder}>
                  Open folder
                </button>
              </div>
              {deleteAfter && !plan && (
                <p role="alert">
                  Rehearse the transfer and review the source list before
                  confirming deletion.
                </p>
              )}
              {plan?.payload === payload && (
                <section className="rehearsal">
                  <b>
                    {plan.files.length} outputs · {formatBytes(plan.estimated)}{" "}
                    estimated ·{" "}
                    {plan.free == null
                      ? "Free space unknown"
                      : formatBytes(plan.free) + " free"}
                  </b>
                  <p>
                    {plan.warning} Names and skips are rechecked when saving.{" "}
                    {deleteAfter &&
                      "Only listed sources with verified saves are eligible for permanent removal. A JPG alone loses original data."}
                  </p>
                  <ol start={page + 1}>
                    {plan.files.slice(page, page + 20).map((file, i) => (
                      <li key={i}>
                        <strong>{file.action}</strong> · {file.source}
                        <br />→ {file.path}
                      </li>
                    ))}
                  </ol>
                  <div className="row">
                    {page > 0 && (
                      <button onClick={() => move(page - 20)}>Previous</button>
                    )}
                    {page + 20 < plan.files.length && (
                      <button onClick={() => move(page + 20)}>Next 20</button>
                    )}
                  </div>
                </section>
              )}
              {deleteAfter && plan?.payload === payload && (
                <label className="mt-3 flex cursor-pointer items-start gap-2.5 text-[13px] font-medium text-red-700 dark:text-red-300">
                  <input
                    type="checkbox"
                    checked={deleteConfirmed}
                    onChange={(e) => setDeleteConfirmed(e.target.checked)}
                    className="mt-0.5 h-4 w-4 shrink-0 accent-red-500"
                  />
                  <span className="flex items-start gap-1.5">
                    <AlertTriangle size={15} className="mt-0.5 shrink-0" />I
                    understand: saved items will be permanently deleted from the
                    iPhone.
                  </span>
                </label>
              )}
            </div>

            {error && (
              <p
                role="alert"
                className="rounded-[12px] bg-red-500/10 px-3.5 py-2.5 text-[13.5px] font-medium text-red-700 dark:text-red-300"
              >
                {error}
              </p>
            )}

            <div className="flex gap-2.5 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="flex-1 rounded-full bg-black/[0.05] py-3 text-[15px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={
                  checking ||
                  (deleteAfter &&
                    (!deleteConfirmed || plan?.payload !== payload))
                }
                onClick={start}
                className="flex flex-[2] items-center justify-center gap-2 rounded-full bg-[#0a84ff] py-3 text-[15px] font-semibold text-white shadow-[0_8px_24px_rgba(10,132,255,0.4)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2"
              >
                <Download size={17} /> Start saving
              </button>
            </div>
          </div>
        )}

        {phase === "running" && job && (
          <div className="space-y-5">
            <div className="flex items-center gap-4">
              <div className="relative h-[72px] w-[72px] shrink-0" aria-hidden>
                <svg viewBox="0 0 72 72" className="h-full w-full -rotate-90">
                  <circle
                    cx="36"
                    cy="36"
                    r="31"
                    fill="none"
                    strokeWidth="7"
                    className="stroke-black/10 dark:stroke-white/12"
                  />
                  <circle
                    cx="36"
                    cy="36"
                    r="31"
                    fill="none"
                    stroke="#0a84ff"
                    strokeWidth="7"
                    strokeLinecap="round"
                    strokeDasharray={2 * Math.PI * 31}
                    strokeDashoffset={2 * Math.PI * 31 * (1 - percent / 100)}
                    className="transition-[stroke-dashoffset] duration-300"
                  />
                </svg>
                <span className="absolute inset-0 flex items-center justify-center text-[15px] font-bold tabular-nums">
                  {percent}%
                </span>
              </div>
              <div className="min-w-0">
                <p className="truncate text-[15px] font-semibold">
                  {job.current_name || "Preparing…"}
                </p>
                <p className="mt-0.5 text-[13px] text-neutral-500 tabular-nums dark:text-neutral-400">
                  <progress
                    className="block"
                    aria-label="Current file"
                    max={job.file_total || 1}
                    value={job.file_bytes || 0}
                  />
                  {job.done.toLocaleString()} of {job.total.toLocaleString()}{" "}
                  items · {formatBytes(job.bytes_done)} of{" "}
                  {formatBytes(job.bytes_total)}
                </p>
                <p className="text-[13px] text-neutral-500 tabular-nums dark:text-neutral-400">
                  {job.saved} saved · {job.skipped} skipped · {job.failed}{" "}
                  failed
                </p>
                <p
                  className="text-[13px] font-medium text-[#0a84ff] tabular-nums"
                  aria-live="polite"
                >
                  {rateLabel
                    ? `${rateLabel}${etaLabel ? ` · ${etaLabel}` : ""}`
                    : "Measuring speed…"}
                </p>
              </div>
            </div>
            <div
              className="h-2 overflow-hidden rounded-full bg-black/[0.07] dark:bg-white/[0.1]"
              role="progressbar"
              aria-live="polite"
              aria-valuenow={percent}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-label="Save progress"
            >
              <div
                className="h-full rounded-full bg-[#0a84ff] transition-[width] duration-300"
                style={{ width: `${percent}%` }}
              />
            </div>
            <button
              type="button"
              onClick={cancel}
              className="w-full rounded-full bg-black/[0.05] py-3 text-[15px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
            >
              Cancel save
            </button>
          </div>
        )}

        {phase === "done" && job && (
          <div className="space-y-5">
            <div className="flex items-center gap-3">
              <CheckCircle2
                size={34}
                className={
                  job.state === "cancelled"
                    ? "text-amber-500"
                    : "text-emerald-500"
                }
              />
              <p className="text-[15px] leading-snug">
                {(job.failed > 0 || job.state === "cancelled") && (
                  <span className="block">
                    Resume unfinished files in Activity. Originals stay on the
                    phone during retries.
                  </span>
                )}
                <strong>{job.saved.toLocaleString()} saved</strong>
                {job.skipped > 0 && (
                  <>, {job.skipped.toLocaleString()} skipped (already there)</>
                )}
                {job.failed > 0 && <>, {job.failed.toLocaleString()} failed</>}
                {job.deleted > 0 && (
                  <>, {job.deleted.toLocaleString()} deleted from iPhone</>
                )}
                .
              </p>
            </div>
            {job.errors.length > 0 && (
              <ul className="nice-scroll max-h-32 space-y-1 overflow-y-auto rounded-[12px] bg-red-500/[0.07] px-3.5 py-2.5 text-[12.5px] text-red-700 dark:text-red-300">
                {job.errors.slice(0, 20).map((message, i) => (
                  <li key={i}>{message}</li>
                ))}
              </ul>
            )}
            {error && (
              <p className="text-[13px] text-amber-600 dark:text-amber-400">
                {error}
              </p>
            )}
            <div className="flex gap-2.5">
              <button
                type="button"
                onClick={openFolder}
                className="flex flex-1 items-center justify-center gap-2 rounded-full bg-black/[0.05] py-3 text-[15px] font-semibold transition hover:bg-black/[0.09] focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
              >
                <FolderOpen size={17} /> Open folder
              </button>
              <button
                type="button"
                onClick={onClose}
                className="flex-1 rounded-full bg-[#0a84ff] py-3 text-[15px] font-semibold text-white shadow-[0_8px_24px_rgba(10,132,255,0.4)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] focus-visible:ring-offset-2"
              >
                Done
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
