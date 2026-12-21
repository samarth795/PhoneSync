import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  ClipboardPaste,
  Copy,
  FileUp,
  Loader2,
  Send,
  Trash2,
} from "lucide-react";
import {
  api,
  copyText,
  formatBytes,
  latestTextFrom,
  normalizeShareFiles,
  normalizeTextEntries,
} from "../lib.js";

/**
 * Desktop side of share/clipboard for an active Wi-Fi session:
 * send files + text to the phone, see text the phone sent back.
 * Polls while mounted (parent only mounts it during a session).
 */
export default function SharePanel() {
  const [history, remember] = useState([]);
  const [files, setFiles] = useState([]);
  const [receivedText, setReceivedText] = useState(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [sendingText, setSendingText] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [sentTick, setSentTick] = useState(false);
  const inputRef = useRef(null);

  const refresh = useCallback(async () => {
    try {
      const [filesData, textData] = await Promise.all([
        api("/api/share/files"),
        api("/api/share/text"),
      ]);
      remember(textData.history || []);
      setFiles(normalizeShareFiles(filesData));
      setReceivedText(latestTextFrom(normalizeTextEntries(textData), true));
    } catch {
      /* keep last state; next poll retries */
    }
  }, []);

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 3000);
    return () => clearInterval(id);
  }, [refresh]);

  const addFiles = async (fileList) => {
    const list = [...(fileList || [])];
    if (!list.length || busy) return;
    setBusy(true);
    setError(null);
    const failures = [];

    for (const file of list) {
      try {
        const form = new FormData();

        form.append("file", file, file.name);
        await api("/api/share/files", { method: "POST", body: form });
      } catch (err) {
        failures.push(`${file.name}: ${err.message}`);
      }
    }
    if (failures.length) setError(failures.join(" · "));
    await refresh();
    setBusy(false);
  };

  const removeFile = async (file) => {
    setFiles((prev) => prev.filter((f) => f.id !== file.id));
    try {
      await api(`/api/share/files/${encodeURIComponent(file.id)}`, {
        method: "DELETE",
      });
    } catch (err) {
      setError(err.message);
    }
    refresh();
  };

  const sendText = async () => {
    const text = draft.trim();
    if (!text || sendingText) return;
    setSendingText(true);
    setError(null);
    try {
      await api("/api/share/text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, from_phone: false }),
      });
      setDraft("");
      setSentTick(true);
      setTimeout(() => setSentTick(false), 1800);
    } catch (err) {
      setError(err.message);
    } finally {
      setSendingText(false);
    }
  };

  const copyReceived = async () => {
    if (!receivedText) return;
    if (await copyText(receivedText.text)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } else {
      setError("Copy failed — select the text and copy it manually.");
    }
  };

  return (
    <section
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        addFiles(e.dataTransfer.files);
      }}
      className="glass rise-in mt-6 rounded-[28px] p-7"
      aria-label="Send to phone"
    >
      <div className="flex items-center gap-3">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[14px] bg-[#bf5af2]/15 text-[#bf5af2]">
          <Send size={20} />
        </div>
        <div>
          <h3 className="text-[18px] font-bold tracking-tight">
            Send to phone
          </h3>
          <p className="text-[13px] text-neutral-500 dark:text-neutral-400">
            Drop files here. Shared files and the last ten messages expire with
            this session.
          </p>
        </div>
      </div>

      <div className="mt-5 grid gap-6 md:grid-cols-2">
        <div>
          <input
            ref={inputRef}
            type="file"
            multiple
            className="hidden"
            aria-label="Choose files to send to phone"
            onChange={(e) => {
              addFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragOver(false);
              addFiles(e.dataTransfer.files);
            }}
            className={`flex w-full flex-col items-center rounded-[20px] border-2 border-dashed px-4 py-6 text-center transition focus-visible:ring-2 focus-visible:ring-[#0a84ff] ${
              dragOver
                ? "border-[#0a84ff] bg-[#0a84ff]/10"
                : "border-black/15 bg-black/[0.03] hover:bg-black/[0.05] dark:border-white/20 dark:bg-white/[0.04] dark:hover:bg-white/[0.07]"
            }`}
          >
            {busy ? (
              <Loader2 size={26} className="animate-spin text-[#0a84ff]" />
            ) : (
              <FileUp size={26} className="text-[#0a84ff]" />
            )}
            <span className="mt-2 text-[14.5px] font-semibold">
              {busy ? "Adding…" : "Drop files here or click to choose"}
            </span>
            <span className="mt-0.5 text-[12.5px] text-neutral-500 dark:text-neutral-400">
              The phone can download them from its page
            </span>
          </button>

          {files.length > 0 && (
            <ul className="nice-scroll mt-3 max-h-44 space-y-1 overflow-y-auto pr-1">
              {files.map((file) => (
                <li
                  key={file.id}
                  className="flex items-center gap-2 rounded-[12px] bg-black/[0.04] px-3 py-2 text-[13px] dark:bg-white/[0.06]"
                >
                  <span className="min-w-0 flex-1 truncate font-medium">
                    {file.name}
                  </span>
                  {file.size !== null && (
                    <span className="shrink-0 text-neutral-500 tabular-nums">
                      {formatBytes(file.size)}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => removeFile(file)}
                    aria-label={`Stop sharing ${file.name}`}
                    className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-black/[0.05] transition hover:bg-red-500/15 hover:text-red-500 focus-visible:ring-2 focus-visible:ring-[#0a84ff] dark:bg-white/[0.09]"
                  >
                    <Trash2 size={14} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div>
          <label
            htmlFor="share-text"
            className="mb-1.5 block text-[13px] font-semibold"
          >
            Text for the phone
          </label>
          <textarea
            id="share-text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            rows={3}
            placeholder="Paste a link, code or note…"
            className="w-full resize-none rounded-[14px] border border-black/10 bg-white/60 px-3.5 py-2.5 text-[14px] outline-none focus:ring-2 focus:ring-[#0a84ff]/60 dark:border-white/15 dark:bg-white/[0.07]"
          />
          <button
            type="button"
            onClick={sendText}
            disabled={!draft.trim() || sendingText}
            className="spring mt-2 flex w-full items-center justify-center gap-2 rounded-full bg-[#0a84ff] py-2.5 text-[14.5px] font-semibold text-white shadow-[0_8px_24px_rgba(10,132,255,0.4)] transition hover:bg-[#0077ed] focus-visible:ring-2 focus-visible:ring-[#0a84ff] disabled:opacity-50"
          >
            {sendingText ? (
              <Loader2 size={16} className="animate-spin" />
            ) : sentTick ? (
              <CheckCircle2 size={16} />
            ) : (
              <Send size={16} />
            )}
            {sentTick ? "Sent to phone" : "Send text to phone"}
          </button>

          {receivedText && (
            <div className="mt-4 rounded-[16px] bg-black/[0.04] p-3.5 dark:bg-white/[0.06]">
              <p className="flex items-center gap-1.5 text-[12.5px] font-semibold text-neutral-500 dark:text-neutral-400">
                <ClipboardPaste size={14} className="text-[#bf5af2]" /> From
                your phone
              </p>
              <p className="mt-1.5 text-[14px] break-words whitespace-pre-wrap select-text">
                {receivedText.text}
              </p>
              <button
                type="button"
                onClick={copyReceived}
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
        </div>
      </div>

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-[14px] bg-red-500/12 px-4 py-3 text-[13.5px] font-medium text-red-600 dark:text-red-400"
        >
          {error}
        </p>
      )}
      <details>
        <summary>Session messages ({history.length})</summary>
        {history.map((m, i) => (
          <p className="path" key={i}>
            {m.direction} · {m.text}
          </p>
        ))}
      </details>
    </section>
  );
}
