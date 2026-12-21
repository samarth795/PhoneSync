import { useState, useEffect, useCallback } from "react";
import { api, formatBytes, useTransferRate } from "../lib";
import { post, tell } from "../actions";

export default function TransferCenter({ go, refresh }) {
  const [jobs, set] = useState(null),
    [error, fail] = useState(""),
    [busy, working] = useState(false);
  const load = useCallback(async () => {
    try {
      set(await api("/api/transfers"));
    } catch (e) {
      fail(e.message);
    }
  }, []);
  useEffect(() => {
    load();
    const timer = setInterval(load, 3000);
    return () => clearInterval(timer);
  }, [load]);
  async function act(fn) {
    fail("");
    working(true);
    try {
      await fn();
      await load();
    } catch (e) {
      fail(e.message);
    } finally {
      working(false);
    }
  }
  return (
    <div className="dashboard nice-scroll">
      <div className="hero">
        <small>ON THIS COMPUTER</small>
        <h2>Transfers</h2>
        <p>
          Resume retries unfinished files with the original options. Deletion
          stays off. For Wi-Fi, stop the old session and reselect the requested
          files on your phone.
        </p>
      </div>
      {error && <p role="alert">{error}</p>}
      {jobs?.length === 0 && <p>No transfers recorded yet.</p>}
      {jobs?.map((job) => {
        const url = "/api/transfers/" + job.id,
          wifi = job.device === "wifi",
          p = job.progress;
        return (
          <article key={job.id}>
            <strong>
              {wifi ? "Wi-Fi" : "USB"} · {job.status} ·{" "}
              {new Date(job.started * 1000).toLocaleString()}
            </strong>
            <p className="path">{job.destination}</p>
            <p>
              {job.saved} saved · {job.skipped} skipped · {job.failed} failed ·{" "}
              {job.remaining} unfinished
            </p>
            {p && <LiveProgress key={p.job_id} p={p} />}
            <div className="row">
              {p && (
                <button
                  onClick={() =>
                    act(() =>
                      api("/api/save-jobs/" + p.job_id + "/cancel", post()),
                    )
                  }
                >
                  Cancel
                </button>
              )}
              {!p && job.status !== "receiving" && job.remaining > 0 && (
                <button
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      if (
                        wifi &&
                        !confirm(
                          "Start a new session? The connected phone will see the names of unfinished uploads.",
                        )
                      )
                        return;
                      const next = await api(url + "/resume", post());
                      if (next.wifi) go("wifi");
                      else {
                        tell("Retry started. Originals stay on the phone.");
                        refresh();
                      }
                    })
                  }
                >
                  {job.failed ? "Retry failed and unfinished" : "Resume"}
                </button>
              )}
              <button
                onClick={() =>
                  act(() =>
                    api("/api/open-folder", post({ path: job.destination })),
                  )
                }
              >
                Open destination
              </button>
              <a
                download={"PhoneSync-" + job.id + ".json"}
                href={
                  "data:application/json;charset=utf-8," +
                  encodeURIComponent(JSON.stringify(job, null, 2))
                }
              >
                Download summary
              </a>
              {!p && job.status !== "receiving" && (
                <button
                  onClick={() =>
                    act(async () => {
                      await api(url, { method: "DELETE" });
                      tell(
                        "Record discarded. Files unchanged.",
                        "record",
                        async () => {
                          await api(url + "/restore", post());
                          await load();
                        },
                      );
                    })
                  }
                >
                  Discard record
                </button>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}

function LiveProgress({ p }) {
  const { rateLabel, etaLabel } = useTransferRate(
    p.bytes_done,
    p.bytes_total,
    true,
  );
  return (
    <div role="status">
      {p.current_name} · {formatBytes(p.bytes_done)} of{" "}
      {formatBytes(p.bytes_total)} · {rateLabel} · {etaLabel}
      <progress
        aria-label="Transfer progress"
        max={p.bytes_total || 1}
        value={p.bytes_done}
      />
    </div>
  );
}
