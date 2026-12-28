import { useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Copy,
  Download,
  ImagePlus,
  Loader2,
  MonitorDown,
  Play,
  Send,
  ShieldCheck,
  Trash2,
  UploadCloud,
  X,
} from "lucide-react";
import {
  copyText,
  formatBytes,
  latestTextFrom,
  normalizeShareFiles,
  normalizeTextEntries,
  useTransferRate,
} from "../lib.js";

function uploadOne(file, token, ticket, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload/files");
    xhr.setRequestHeader("X-Upload-Token", token);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(e.loaded / e.total);
    };
    xhr.onload = () => {
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else
        reject(
          new Error(data?.error?.message || `Upload failed (${xhr.status})`),
        );
    };
    xhr.onerror = () =>
      reject(
        new Error(
          "Connection lost. Stay on the same Wi-Fi and keep this page open.",
        ),
      );
    const form = new FormData();
    form.append("file", file, file.name);
    form.append("ticket", ticket);
    if (file.lastModified)
      form.append("last_modified", String(file.lastModified));
    xhr.send(form);
  });
}

/** Files + text the computer shared into this session, plus text back. */
function FromComputer({ token, expire }) {
  const [history, remember] = useState([]);
  const [files, setFiles] = useState([]);
  const [computerText, setComputerText] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sentTick, setSentTick] = useState(false);
  const [copied, setCopied] = useState(false);
  const [downloadingId, setDownloadingId] = useState(null);
  const [error, setError] = useState(null);

  const headers = { "X-Upload-Token": token };

  useEffect(() => {
    if (!token) return;
    let cancelled = false;
    const refresh = async () => {
      try {
        const [filesRes, textRes] = await Promise.all([
          fetch("/api/upload/share", { headers }),
          fetch("/api/upload/text", { headers }),
        ]);
        if (cancelled) return;
        setError((e) => (e?.startsWith("Offline") ? null : e));
        if ([401, 429].includes(filesRes.status)) {
          expire();
          return;
        }
        if (filesRes.ok)
          setFiles(
            normalizeShareFiles(await filesRes.json().catch(() => null)),
          );
        if (textRes.ok) {
          const data = await textRes.json().catch(() => null);
          remember(data?.history || []);
          setComputerText(latestTextFrom(normalizeTextEntries(data), false));
        }
      } catch {
        if (!cancelled) setError("Offline · retrying every three seconds");
      }
    };
    refresh();
    const id = setInterval(refresh, 3000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  const [progress, track] = useState(0);
  const [retry, failed] = useState(null);
  const download = async (file) => {
    track(0);
    failed(null);
    setDownloadingId(file.id);
    setError(null);
    try {
      const path = "/api/upload/share/" + encodeURIComponent(file.id);
      if (file.size > 24 * 1024 ** 2) {
        // Hand large Range-capable downloads to Safari. No giant Blob allocation.
        const a = document.createElement("a");
        a.href = path + "?token=" + encodeURIComponent(token);
        a.download = file.name;
        a.rel = "noreferrer";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setError(
          "Check browser Downloads for progress. Tap Save again to retry.",
        );
        return;
      }
      const res = await fetch(path, { headers });
      if (!res.ok) throw new Error(`Download failed (${res.status})`);
      const reader = res.body.getReader(),
        chunks = [];
      let bytes = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        bytes += value.length;
        chunks.push(value);
        track(Math.round((100 * bytes) / file.size));
      }
      if (bytes !== file.size)
        throw new Error(
          "Incomplete download. Retry while the phone is connected.",
        );
      const blob = new Blob(chunks, { type: file.type });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (err) {
      failed(file.id);
      setError(err.message);
    } finally {
      setDownloadingId(null);
    }
  };

  const sendText = async () => {
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    setError(null);
    try {
      const res = await fetch("/api/upload/text", {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ text, from_phone: true }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => null);
        throw new Error(data?.error?.message || `Send failed (${res.status})`);
      }
      setDraft("");
      setSentTick(true);
      setTimeout(() => setSentTick(false), 1800);
    } catch (err) {
      setError(err.message);
    } finally {
      setSending(false);
    }
  };

  const copyComputerText = async () => {
    if (!computerText) return;
    if (await copyText(computerText.text)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } else {
      setError("Copy failed — long-press the text to copy it manually.");
    }
  };

  return (
    <section
      className="glass rise-in mt-6 rounded-[28px] p-6"
      aria-label="Files &amp; text from computer"
    >
      <h2 className="flex items-center gap-2 text-[18px] font-bold tracking-tight">
        <MonitorDown size={20} className="text-[#bf5af2]" /> Files &amp; text
        from computer
      </h2>

      {files.length > 0 ? (
        <ul className="mt-4 space-y-2">
          {files.map((file) => (
            <li
              key={file.id}
              className="flex items-center gap-3 rounded-[16px] bg-black/[0.04] px-3.5 py-2.5 dark:bg-white/[0.06]"
            >
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-semibold">
                  {file.name}
                </span>
                {file.size !== null && (
                  <span className="block text-[12px] text-neutral-500 tabular-nums">
                    {formatBytes(file.size)} · {file.type}
                  </span>
                )}
              </span>
              <button
                type="button"
                onClick={() => download(file)}
                disabled={!!downloadingId}
                aria-label={`Download ${file.name}`}
                className="flex shrink-0 items-center gap-1.5 rounded-full bg-[#0a84ff] px-4 py-2 text-[13.5px] font-semibold text-white shadow-[0_6px_18px_rgba(10,132,255,0.4)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-60"
              >
                {downloadingId === file.id ? (
                  <Loader2 size={15} className="animate-spin" />
                ) : (
                  <Download size={15} />
                )}
                {downloadingId === file.id
                  ? progress + "%"
                  : retry === file.id
                    ? "Retry"
                    : "Save"}
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[13.5px] text-neutral-500 dark:text-neutral-400">
          Files sent from the computer will appear here to download.
        </p>
      )}

      {computerText && (
        <div className="mt-4 rounded-[16px] bg-black/[0.04] p-3.5 dark:bg-white/[0.06]">
          <p className="text-[12.5px] font-semibold text-neutral-500 dark:text-neutral-400">
            Text from computer
          </p>
          <p className="mt-1 text-[14.5px] break-words whitespace-pre-wrap select-text">
            {computerText.text}
          </p>
          <button
            type="button"
            onClick={copyComputerText}
            className="glass-chip mt-2.5 flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-semibold"
          >
            {copied ? (
              <CheckCircle2 size={14} className="text-emerald-500" />
            ) : (
              <Copy size={14} />
            )}
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      )}

      <label
        htmlFor="phone-share-text"
        className="mt-5 mb-1.5 block text-[13px] font-semibold"
      >
        Send text to computer
      </label>
      <textarea
        id="phone-share-text"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        rows={2}
        placeholder="Paste a link, code or note…"
        className="w-full resize-none rounded-[14px] border border-black/10 bg-white/70 px-3.5 py-2.5 text-[15px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:border-white/15 dark:bg-white/[0.07]"
      />
      <button
        type="button"
        onClick={sendText}
        disabled={!draft.trim() || sending}
        className="spring mt-2 flex w-full items-center justify-center gap-2 rounded-full bg-[#bf5af2] py-3 text-[15px] font-semibold text-white shadow-[0_10px_28px_rgba(191,90,242,0.45)] transition hover:brightness-110 focus-visible:ring-2 focus-visible:ring-[#bf5af2] disabled:opacity-50"
      >
        {sending ? (
          <Loader2 size={17} className="animate-spin" />
        ) : sentTick ? (
          <CheckCircle2 size={17} />
        ) : (
          <Send size={17} />
        )}
        {sentTick ? "Sent to computer" : "Send text to computer"}
      </button>

      {error && (
        <p
          role="alert"
          className="mt-3 rounded-[12px] bg-red-500/12 px-3.5 py-2.5 text-[13px] font-medium text-red-600 dark:text-red-400"
        >
          {error}
        </p>
      )}
      <details>
        <summary>Messages · last ten during this session</summary>
        {history.map((m, i) => (
          <p className="path" key={i}>
            {m.direction} · {m.text}
          </p>
        ))}
      </details>
    </section>
  );
}

export default function UploadPage() {
  const params = new URLSearchParams(window.location.search);
  const [token, setToken] = useState(params.get("token") || "");
  const [code, setCode] = useState("");
  const [info, setInfo] = useState(null);
  const [infoError, setInfoError] = useState(null);
  const [checking, setChecking] = useState(Boolean(params.get("token")));
  const [items, setItems] = useState([]); // {id,file,url,progress,state,error}
  const [sending, setSending] = useState(false);
  const tickets = useRef(new Map());
  const [queueError, queueFail] = useState("");
  const [clock, tick] = useState(Date.now());
  useEffect(() => {
    if (!info) return;
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [info]);
  const inputRef = useRef(null);

  const verify = async (credential) => {
    setChecking(true);
    setInfoError(null);
    try {
      const res = await fetch("/api/upload/session-info", {
        headers: { "X-Upload-Token": credential },
      });
      const data = await res.json().catch(() => null);
      if (!res.ok)
        throw new Error(data?.error?.message || "That code did not work.");
      tickets.current.clear();
      setToken(credential);
      setInfo(data);
    } catch (err) {
      setInfo(null);
      setInfoError(err.message);
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    if (token) verify(token);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const totalBytes = useMemo(
    () => items.reduce((s, i) => s + i.file.size, 0),
    [items],
  );
  const overall = useMemo(() => {
    if (!items.length) return 0;
    const loaded = items.reduce((s, i) => s + i.progress * i.file.size, 0);
    return totalBytes ? loaded / totalBytes : 0;
  }, [items, totalBytes]);
  const { rateLabel, etaLabel } = useTransferRate(
    Math.round(overall * totalBytes),
    totalBytes,
    sending,
  );
  const finished =
    items.length > 0 &&
    items.every((i) => i.state === "done" || i.state === "error");
  const succeeded = items.filter((i) => i.state === "done").length;

  const addFiles = (fileList) => {
    const next = [...fileList].map((file) => ({
      id: `${file.name}-${file.size}-${file.lastModified}-${Math.random()}`,
      file,
      url: file.type.startsWith("image/") ? URL.createObjectURL(file) : null,
      progress: 0,
      state: "waiting",
      error: null,
    }));
    setItems((prev) => [...prev, ...next]);
  };

  const remove = (id) =>
    setItems((prev) => {
      const item = prev.find((i) => i.id === id);
      if (item?.url) URL.revokeObjectURL(item.url);
      return prev.filter((i) => i.id !== id);
    });

  const sendAll = async () => {
    setSending(true);
    const queue = items.filter((i) => i.state !== "done");
    queueFail("");
    const unplanned = queue.filter((i) => !tickets.current.has(i.id));
    if (unplanned.length)
      try {
        const response = await fetch("/api/upload/plan", {
          method: "POST",
          headers: {
            "X-Upload-Token": token,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            files: unplanned.map(({ file }) => ({
              name: file.name,
              size: file.size,
              modified: file.lastModified,
            })),
          }),
        });
        const result = await response.json();
        if (!response.ok)
          throw new Error(
            result?.error?.message ||
              "Could not prepare these files. Check sizes and session.",
          );
        unplanned.forEach((i, n) =>
          tickets.current.set(i.id, result.tickets[n]),
        );
      } catch (e) {
        queueFail(e.message);
        setSending(false);
        return;
      }
    let index = 0;
    const worker = async () => {
      while (index < queue.length) {
        const item = queue[index];
        index += 1;
        setItems((prev) =>
          prev.map((i) =>
            i.id === item.id ? { ...i, state: "sending", error: null } : i,
          ),
        );
        try {
          const received = await uploadOne(
            item.file,
            token,
            tickets.current.get(item.id),
            (ratio) =>
              setItems((prev) =>
                prev.map((i) =>
                  i.id === item.id ? { ...i, progress: ratio } : i,
                ),
              ),
          );
          setItems((prev) =>
            prev.map((i) =>
              i.id === item.id
                ? {
                    ...i,
                    state: "done",
                    skipped: received.skipped,
                    progress: 1,
                  }
                : i,
            ),
          );
          tickets.current.delete(item.id);
        } catch (err) {
          setItems((prev) =>
            prev.map((i) =>
              i.id === item.id
                ? { ...i, state: "error", error: err.message }
                : i,
            ),
          );
        }
      }
    };
    await Promise.all([worker(), worker()]);
    setSending(false);
    fetch("/api/upload/session-info", { headers: { "X-Upload-Token": token } })
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setInfo(data);
      })
      .catch(() => {});
  };

  const sendMore = () => {
    items.forEach((i) => i.url && URL.revokeObjectURL(i.url));
    setItems([]);
    inputRef.current?.click();
  };

  return (
    <div className="mesh-bg min-h-full text-neutral-900 dark:text-white">
      <div className="mx-auto flex min-h-full w-full max-w-md flex-col px-5 pt-10 pb-8">
        <header className="text-center">
          <h1 className="text-[28px] font-bold tracking-tight">
            Phone<span className="text-[#0a84ff]">Sync</span>
          </h1>
          <p className="mt-1 text-[15px] text-neutral-500 dark:text-neutral-400">
            {info
              ? `Send photos to ${info.computer_name}`
              : "Send photos to your computer"}
          </p>
          {info && (
            <p className="mt-1 text-[13px] text-neutral-400">
              Saving into “{info.destination_name}” · session ends{" "}
              {new Date(info.expires_at).toLocaleTimeString([], {
                hour: "numeric",
                minute: "2-digit",
              })}
            </p>
          )}
        </header>
        {info && !checking && (
          <nav className="row">
            <a href="#photos">Send photos</a>
            <a href="#sharing">Send text · Receive files and text</a>
          </nav>
        )}
        <div id="sharing">
          {info && !checking && (
            <FromComputer
              token={token}
              expire={() => {
                setInfo(null);
                setInfoError(
                  "Session unavailable. Scan a fresh QR code to reconnect.",
                );
              }}
            />
          )}
        </div>{" "}
        {info && (
          <p className="path">
            Session ·{" "}
            {Math.max(
              0,
              Math.ceil((Date.parse(info.expires_at) - clock) / 60000),
            )}{" "}
            min remaining
          </p>
        )}
        {info?.remaining?.length > 0 && (
          <p className="path" role="status">
            Reselect only these unfinished uploads · {info.remaining.join(", ")}
          </p>
        )}
        {queueError && <p role="alert">{queueError}</p>}
        <div id="photos" />
        {checking ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-3 py-20 text-neutral-500">
            <Loader2 className="animate-spin text-[#0a84ff]" size={30} />
            <p className="text-[14.5px] font-medium">
              Connecting to your computer…
            </p>
          </div>
        ) : !info ? (
          <section className="glass rise-in mt-8 rounded-[28px] p-6">
            <h2 className="text-[18px] font-bold tracking-tight">
              Enter the 6-digit code
            </h2>
            <p className="mt-1.5 text-[14px] leading-relaxed text-neutral-500 dark:text-neutral-400">
              Start a Wi-Fi upload session in PhoneSync on your computer, then
              type the code it shows — or scan its QR code with your camera.
            </p>
            {infoError && (
              <p
                role="alert"
                className="mt-4 rounded-[14px] bg-red-500/12 px-4 py-3 text-[13.5px] font-medium text-red-600 dark:text-red-400"
              >
                {infoError}
              </p>
            )}
            <input
              value={code}
              onChange={(e) =>
                setCode(e.target.value.replace(/\D/g, "").slice(0, 6))
              }
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="000000"
              aria-label="6-digit upload code"
              className="mt-5 w-full rounded-[18px] border border-black/10 bg-white/70 py-4 text-center font-mono text-[30px] font-bold tracking-[0.35em] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:border-white/15 dark:bg-white/[0.07]"
            />
            <button
              type="button"
              disabled={code.length !== 6}
              onClick={() => verify(code)}
              className="spring mt-4 w-full rounded-full bg-[#0a84ff] py-3.5 text-[16px] font-semibold text-white shadow-[0_12px_32px_rgba(10,132,255,0.45)] disabled:opacity-50"
            >
              Connect
            </button>
          </section>
        ) : finished && succeeded === items.length ? (
          <section className="glass rise-in mt-8 flex flex-col items-center rounded-[28px] p-8 text-center">
            <CheckCircle2
              size={56}
              className="text-emerald-500"
              strokeWidth={1.6}
            />
            <h2 className="mt-4 text-[22px] font-bold tracking-tight">
              {succeeded} {succeeded === 1 ? "file" : "files"} sent
            </h2>
            <p className="mt-1.5 text-[14.5px] text-neutral-500 dark:text-neutral-400">
              {items.filter((i) => i.skipped).length} already present. Files are
              in “{info.destination_name}” on {info.computer_name}.
              {items.some((i) => i.state === "error") &&
                " Some files failed — check the list below and retry."}
            </p>
            <button
              type="button"
              onClick={sendMore}
              className="spring mt-6 w-full rounded-full bg-[#0a84ff] py-3.5 text-[16px] font-semibold text-white shadow-[0_12px_32px_rgba(10,132,255,0.45)]"
            >
              Send more
            </button>
          </section>
        ) : (
          <>
            <input
              ref={inputRef}
              type="file"
              accept="image/*,video/*"
              multiple
              className="hidden"
              aria-label="Select photos and videos"
              onChange={(e) => {
                addFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="glass spring rise-in mt-8 flex w-full flex-col items-center rounded-[28px] px-6 py-9"
            >
              <span className="flex h-16 w-16 items-center justify-center rounded-[22px] bg-[#0a84ff]/15 text-[#0a84ff]">
                <ImagePlus size={30} />
              </span>
              <span className="mt-4 text-[18px] font-bold tracking-tight">
                Select Photos
              </span>
              <span className="mt-1 text-[13.5px] text-neutral-500 dark:text-neutral-400">
                Pick as many as you like — photos and videos
              </span>
            </button>

            {items.length > 0 && (
              <>
                <div className="mt-6 grid grid-cols-3 gap-2.5">
                  {items.map((item) => (
                    <div
                      key={item.id}
                      className="relative aspect-square overflow-hidden rounded-[18px] bg-neutral-300/60 shadow-[0_6px_20px_rgba(0,0,0,0.16)] dark:bg-neutral-800"
                    >
                      {item.url ? (
                        <img
                          src={item.url}
                          alt=""
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <span className="flex h-full w-full flex-col items-center justify-center gap-1 text-white">
                          <Play size={24} fill="currentColor" />
                          <span className="px-2 text-center text-[10px] font-medium break-all">
                            {item.file.name}
                          </span>
                        </span>
                      )}
                      {item.state === "sending" && (
                        <span className="absolute inset-x-0 bottom-0 h-1.5 bg-black/30">
                          <span
                            className="block h-full bg-[#0a84ff] transition-[width] duration-200"
                            style={{
                              width: `${Math.round(item.progress * 100)}%`,
                            }}
                          />
                        </span>
                      )}
                      {item.state === "done" && (
                        <span className="absolute inset-0 flex items-center justify-center bg-black/35">
                          <CheckCircle2 size={30} className="text-white" />
                        </span>
                      )}
                      {item.state === "error" && (
                        <span className="absolute inset-0 flex items-center justify-center bg-red-600/45 px-2 text-center text-[11px] font-semibold text-white">
                          Failed — tap Upload to retry
                        </span>
                      )}
                      {!sending && item.state !== "done" && (
                        <button
                          type="button"
                          onClick={() => remove(item.id)}
                          aria-label={`Remove ${item.file.name}`}
                          className="absolute top-1.5 right-1.5 flex h-7 w-7 items-center justify-center rounded-full bg-black/55 text-white backdrop-blur-md"
                        >
                          <X size={14} />
                        </button>
                      )}
                    </div>
                  ))}
                </div>

                <p className="mt-4 text-center text-[13.5px] font-medium text-neutral-500 tabular-nums dark:text-neutral-400">
                  {succeeded} done · {items.filter((i) => i.skipped).length}{" "}
                  skipped · {items.filter((i) => i.state === "error").length}{" "}
                  failed ·{items.length} selected · {formatBytes(totalBytes)}
                  {items
                    .filter((i) => i.state === "sending")
                    .map((i) => (
                      <span className="path block" key={i.id}>
                        {i.file.name} · {Math.round(i.progress * 100)}%
                      </span>
                    ))}
                  {sending && ` · ${Math.round(overall * 100)}% sent`}
                  {sending && rateLabel && (
                    <span className="font-semibold text-[#0a84ff]">
                      {` · ${rateLabel}${etaLabel ? ` · ${etaLabel}` : ""}`}
                    </span>
                  )}
                </p>
                {sending && (
                  <div
                    className="mt-2 h-2 overflow-hidden rounded-full bg-black/10 dark:bg-white/12"
                    role="progressbar"
                    aria-valuenow={Math.round(overall * 100)}
                    aria-valuemin="0"
                    aria-valuemax="100"
                  >
                    <div
                      className="h-full rounded-full bg-[#0a84ff] transition-[width] duration-200"
                      style={{ width: `${Math.round(overall * 100)}%` }}
                    />
                  </div>
                )}
                <button
                  type="button"
                  onClick={sendAll}
                  disabled={sending}
                  className="spring mt-4 flex w-full items-center justify-center gap-2 rounded-full bg-[#0a84ff] py-4 text-[17px] font-semibold text-white shadow-[0_14px_36px_rgba(10,132,255,0.5)] disabled:opacity-60"
                >
                  {sending ? (
                    <Loader2 size={19} className="animate-spin" />
                  ) : (
                    <UploadCloud size={19} />
                  )}
                  {sending
                    ? "Sending… keep this page open"
                    : `Upload ${items.length} ${items.length === 1 ? "file" : "files"}`}
                </button>
                {!sending && items.some((i) => i.state === "error") && (
                  <p className="mt-3 flex items-center justify-center gap-1.5 text-[13px] text-neutral-500">
                    <Trash2 size={14} /> {items.find((i) => i.error)?.error} Tap
                    Upload to retry unfinished files.
                  </p>
                )}
              </>
            )}
          </>
        )}
        <footer className="mt-auto pt-10 text-center text-[12.5px] leading-relaxed text-neutral-400">
          <p className="flex items-center justify-center gap-1.5 font-medium">
            <ShieldCheck size={14} className="text-emerald-500" />
            Direct to your computer over Wi-Fi — nothing goes to the cloud.
          </p>
          <p className="mt-1.5">
            Note: Safari may send HEIC photos as JPG. For original HEIC files,
            use the USB cable in PhoneSync.
          </p>
        </footer>
      </div>
    </div>
  );
}
