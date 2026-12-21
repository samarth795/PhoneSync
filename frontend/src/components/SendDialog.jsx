import { useEffect, useState } from "react";
import { api } from "../lib";
import { post, tell } from "../actions";
import WifiUpload from "./WifiUpload";

export default function SendDialog({ device, items, close }) {
  const [session, set] = useState(),
    [privateCopy, choose] = useState(false),
    [motion, include] = useState(true),
    [error, fail] = useState(""),
    [busy, work] = useState(false),
    [warnings, report] = useState(null);
  const base = "/api/devices/" + encodeURIComponent(device.id);
  useEffect(() => {
    let alive = true;
    const poll = () =>
      api("/api/upload-session")
        .then((s) => {
          if (alive) set(s);
        })
        .catch((e) => fail(e.message));
    poll();
    const timer = setInterval(poll, 1800);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    async function inspect() {
      let location = 0,
        unknown = 0;
      for (const item of items.slice(0, 12)) {
        if (controller.signal.aborted) return;
        if (item.kind === "video") {
          unknown++;
          continue;
        }
        try {
          const info = await api(base + "/photos/" + item.id + "/info", {
            signal: controller.signal,
          });
          if (info.has_location) location++;
          else if (!info.width) unknown++;
        } catch {
          unknown++;
        }
      }
      if (!controller.signal.aborted)
        report({ location, unknown: unknown + Math.max(0, items.length - 12) });
    }
    inspect();
    return () => controller.abort();
  }, [items, base]);
  async function send() {
    work(true);
    fail("");
    try {
      const result = await api(
        base + "/share",
        post({
          ids: items.map((i) => i.id),
          private: privateCopy,
          motion,
          session: session.token,
        }),
      );
      tell(result.files.length + " files available in this session.");
      close();
    } catch (e) {
      fail(e.message);
    } finally {
      work(false);
    }
  }
  return (
    <div
      className="dialog-shade"
      role="dialog"
      aria-modal="true"
      aria-label="Send to phone"
    >
      <article className="send-panel">
        <div className="row">
          <button disabled={busy} onClick={close}>
            Close
          </button>
          <h2>Send {items.length} to phone</h2>
        </div>
        {error && <p role="alert">{error}</p>}
        {session?.active ? (
          <>
            <details open={!session.phone_active}>
              <summary>
                {session.phone_active
                  ? "Phone connected · show session"
                  : "Connect your phone · show QR and code"}
              </summary>
              <WifiUpload />
            </details>
            <p>
              Anyone with this session code can download these files until{" "}
              {new Date(session.expires_at).toLocaleTimeString()}. Keep the
              iPhone attached for originals.
            </p>
            <p role="status">
              {warnings
                ? `Location tag detected in ${warnings.location} · ${warnings.unknown} uninspected. Originals may include GPS, names and dates.`
                : "Checking local metadata…"}
            </p>
            <div className="row">
              <button aria-pressed={!privateCopy} onClick={() => choose(false)}>
                Originals
              </button>
              <button
                disabled={items.some((i) => i.kind === "video")}
                aria-pressed={privateCopy}
                onClick={() => choose(true)}
              >
                Private JPG
              </button>
            </div>
            {items.some((i) => i.kind === "video") && (
              <p>Videos are shared as originals only.</p>
            )}
            {privateCopy ? (
              <p>
                Stills only. Re-encodes pixels with a random filename and no
                EXIF or motion. Visible landmarks and text remain. 64 MiB
                session limit.
              </p>
            ) : (
              items.some((i) => i.companion_path) && (
                <label>
                  <input
                    type="checkbox"
                    checked={motion}
                    onChange={(e) => include(e.target.checked)}
                  />{" "}
                  Include Live Photo videos
                </label>
              )
            )}
            <div className="row">
              {items.length > 100 ? (
                <p>Choose up to 100 at once.</p>
              ) : (
                <button disabled={busy} onClick={send}>
                  {busy ? "Preparing…" : "Share with this session"}
                </button>
              )}
            </div>
          </>
        ) : session ? (
          <>
            <p>
              Start Wi-Fi sharing below and scan the QR code. Your selection is
              kept.
            </p>
            <WifiUpload />
          </>
        ) : (
          <p>Checking session…</p>
        )}
      </article>
    </div>
  );
}
