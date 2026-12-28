import { useEffect, useMemo, useRef, useState } from "react";
import { api, formatBytes, previewUrl, thumbUrl } from "../lib";
import { suggestions, timeTwins } from "../analysis";
import { post, tell } from "../actions";
import { bytes, day, candidates, read, write } from "../library";

export function Filters({ value, set, snapshot, restore }) {
  const [presets, update] = useState(() => read("ps-filters", []));
  function store(list) {
    if (write("ps-filters", list)) {
      update(list);
      tell("Filter presets updated", "filters", () => {
        if (
          JSON.stringify(read("ps-filters", [])) !== JSON.stringify(list) ||
          !write("ps-filters", presets)
        )
          throw new Error("Presets changed.");
        update(presets);
      });
    }
  }
  return (
    <details className="tools">
      <summary>Advanced filters</summary>
      <div className="row">
        {Object.entries({
          start: "From",
          end: "Through",
          month: "Month",
          min: "Min MB",
          max: "Max MB",
          mp: "Min MP",
          camera: "Camera, lens or EXIF",
        }).map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              type={
                key === "camera"
                  ? "search"
                  : key === "month"
                    ? "month"
                    : ["start", "end"].includes(key)
                      ? "date"
                      : "number"
              }
              min="0"
              step="any"
              value={value[key] || ""}
              onChange={(e) => set({ ...value, [key]: e.target.value })}
            />
          </label>
        ))}
        <select
          aria-label="Orientation"
          value={value.shape || ""}
          onChange={(e) => set({ ...value, shape: e.target.value })}
        >
          <option value="">Any orientation</option>
          {["Portrait", "Landscape", "Square"].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <button onClick={() => set({})}>Clear advanced</button>
        <button
          onClick={() => {
            const name = prompt("Preset name")?.trim();
            if (name)
              store([
                ...presets.filter((p) => p.name !== name),
                { name, ...snapshot, value },
              ]);
          }}
        >
          Save filters
        </button>
        {presets.map((p) => (
          <span key={p.name}>
            <button onClick={() => restore(p)}>{p.name}</button>
            <button
              aria-label={"Remove " + p.name}
              onClick={() => store(presets.filter((s) => s !== p))}
            >
              ×
            </button>
          </span>
        ))}
      </div>
      <small>
        Dimensions and EXIF use known metadata only. Open Photo info to inspect
        a file locally.
      </small>
    </details>
  );
}

export function Collections({
  books,
  active,
  setActive,
  change,
  selection = [],
  library = [],
}) {
  const current = books.find((b) => b.name === active) || books[0];
  const count = useMemo(() => {
    const ids = new Set(current.ids);
    return library.reduce((s, i) => (ids.has(i.id) ? s + bytes(i) : s), 0);
  }, [current, library]);
  function rename(create) {
    const name = prompt(
      "PhoneSync collection name",
      create ? "" : current.name,
    )?.trim();
    if (!name || books.some((b) => b.name === name)) return;
    change(
      create
        ? [...books, { name, ids: [] }]
        : books.map((b) => (b === current ? { ...b, name } : b)),
    );
    setActive(name);
  }
  return (
    <div className="tools row">
      <select
        aria-label="Local collection"
        value={current.name}
        onChange={(e) => setActive(e.target.value)}
      >
        {books.map((b) => (
          <option key={b.name} value={b.name}>
            {b.name} ({b.ids.length})
          </option>
        ))}
      </select>
      <button onClick={() => rename(true)}>+ Collection</button>
      {selection.length ? (
        <>
          {[true, false].map((add) => (
            <button
              key={String(add)}
              onClick={() => {
                const ids = new Set(current.ids);
                for (const i of selection)
                  add ? ids.add(i.id) : ids.delete(i.id);
                change(
                  books.map((b) =>
                    b === current ? { ...b, ids: [...ids] } : b,
                  ),
                );
              }}
            >
              {add ? "Add" : "Remove"}
            </button>
          ))}
        </>
      ) : (
        <>
          {current !== books[0] && (
            <>
              <button onClick={() => rename(false)}>Rename</button>
              <button
                onClick={() => {
                  if (
                    confirm(
                      "Remove this local collection? Photos stay on your phone.",
                    )
                  ) {
                    change(books.filter((b) => b !== current));
                    setActive(books[0].name);
                  }
                }}
              >
                Delete collection
              </button>
            </>
          )}
          <small>
            {formatBytes(count)} available · PhoneSync only · Apple Photos stays
            unchanged
          </small>
        </>
      )}
    </div>
  );
}

export function Cleanup({
  items,
  deviceId,
  setDuplicates,
  duplicates,
  review,
  setReview,
  selected,
  visible,
  scanKind,
  kind,
  signals,
  setSignals,
  suggest,
}) {
  const [status, report] = useState(""),
    [running, run] = useState(false);
  const controller = useRef();
  useEffect(
    () => () => {
      controller.current?.abort();
      controller.current = null;
    },
    [items],
  );
  async function analyse(mode) {
    kind(mode);
    setReview(false);
    const c = (controller.current = new AbortController());
    run(true);
    setDuplicates(null);
    const candidates = items.filter(
      (i) =>
        i.kind !== "video" &&
        ["heic", "heif", "jpg", "jpeg", "png"].includes(i.extension),
    );
    const data = { ...signals };
    try {
      const pending = candidates.filter((i) => !data[i.id]);
      for (let pos = 0; pos < pending.length; pos += 12) {
        report(
          "Analysing " +
            (candidates.length - pending.length + pos) +
            " / " +
            candidates.length,
        );
        const batch = await api(
          "/api/devices/" + encodeURIComponent(deviceId) + "/analysis",
          {
            ...post({ ids: pending.slice(pos, pos + 12).map((i) => i.id) }),
            signal: c.signal,
          },
        );
        for (const result of batch) data[result.id] = result;
      }
      const groups = suggestions(candidates, data, mode);
      setDuplicates(groups);
      report(
        groups.flat().length +
          " suggestions · " +
          (items.length - candidates.filter((i) => data[i.id]?.usable).length) +
          " unsupported or low-detail",
      );
    } catch (e) {
      report(c.signal.aborted ? "Stopped. Run again to continue." : e.message);
    } finally {
      if (controller.current === c) {
        setSignals(data);
        run(false);
      }
    }
  }
  async function scan() {
    kind("exact");
    setReview(false);
    const c = (controller.current = new AbortController());
    run(true);
    setDuplicates(null);
    const groups = [],
      buckets = candidates(items);
    const total = buckets.reduce((s, g) => s + g.length, 0);
    let n = 0;
    try {
      for (const bucket of buckets) {
        const hashes = new Map();
        for (const i of bucket) {
          report("Checking " + ++n + " of " + total);
          const { hashes: parts } = await api(
            "/api/devices/" +
              encodeURIComponent(deviceId) +
              "/photos/" +
              i.id +
              "/digest",
            { signal: c.signal },
          );
          const key = parts.join("/");
          if (!hashes.has(key)) hashes.set(key, []);
          hashes.get(key).push(i);
        }
        groups.push(...[...hashes.values()].filter((g) => g.length > 1));
      }
      setDuplicates(groups);
      report(groups.length + " exact groups · keep one from each");
    } catch (e) {
      report(c.signal.aborted ? "Scan stopped" : e.message);
    } finally {
      run(false);
    }
  }
  return (
    <div className="tools">
      <div className="row">
        <b>{formatBytes(visible.reduce((a, i) => a + bytes(i), 0))} in view</b>
        <button aria-pressed={review} onClick={() => setReview(!review)}>
          {review ? "Back to results" : "Review queue · " + selected.size}
        </button>
        <button onClick={() => (running ? controller.current.abort() : scan())}>
          {running ? "Stop scan" : "Check exact duplicates"}
        </button>
        {!running && (
          <>
            <button onClick={() => analyse("similar")}>Similar shots</button>
            <button onClick={() => analyse("soft")}>Blur estimate</button>
          </>
        )}
        {duplicates?.length > 0 && scanKind === "similar" && (
          <button
            onClick={() => {
              const ids = new Set(visible.map((i) => i.id));
              suggest(
                duplicates.flatMap((g) =>
                  g
                    .slice(1)
                    .filter((i) => ids.has(i.id))
                    .map((i) => i.id),
                ),
              );
            }}
          >
            Select all but sharpest
          </button>
        )}
        {duplicates && (
          <button
            onClick={() => {
              setDuplicates(null);
              report("");
            }}
          >
            Largest first
          </button>
        )}
        <span role="status">{status}</span>
      </div>
      <small>
        Similar shots use thumbnail detail within 90 seconds. Sharpest is
        suggested first. Soft scenes may be intentional. HEIC/JPG/PNG and Live
        stills only for visual estimates. Exact checks read matching sizes over
        USB. Select items, then Save to review optional deletion. AFC bypasses
        Recently Deleted and may leave ghosts until iOS re-indexes.
      </small>
    </div>
  );
}

export function Insights({ items, counts, newCount, go, pair }) {
  const twins = useMemo(() => timeTwins(items), [items]);
  const [twin, next] = useState(0);
  const match = twins[twin % twins.length];
  const [period, set] = useState("Year");
  const data = useMemo(() => {
    const map = new Map(),
      months = new Map();
    let shots = 0,
      space = 0;
    for (const i of items) {
      const month = day(i).slice(0, 7);
      if (month) months.set(month, (months.get(month) || 0) + 1);
      const key =
        period === "Type"
          ? i.kind.replace("_", " ")
          : month.slice(0, period === "Year" ? 4 : 7) || "Unknown";
      map.set(key, (map.get(key) || 0) + bytes(i));
      if (i.is_screenshot) {
        shots++;
        space += bytes(i);
      }
    }
    return {
      bars: [...map].sort().reverse(),
      busy: [...months].sort((a, b) => b[1] - a[1])[0],
      space,
      shots,
    };
  }, [period, items]);
  return (
    <div className="dashboard nice-scroll">
      <div className="hero">
        <small>ON THIS IPHONE</small>
        <h2>{formatBytes(counts.bytes)}</h2>
        {counts.total.toLocaleString()} items · {counts.photos} photos including{" "}
        {counts.live} Live · {counts.videos} videos
        <p>
          {day(items.at(-1))} — {day(items[0])}
        </p>
      </div>
      <div className="row">
        {["today", "shuffle", "largest", "screenshots"].map((v) => (
          <button key={v} onClick={() => go(v)}>
            {
              {
                today: "On This Day",
                shuffle: "Shuffle",
                largest: "Largest files",
                screenshots: "Screenshots",
              }[v]
            }
          </button>
        ))}
      </div>
      {match && (
        <article className="twins">
          <div>
            <h3>Time twins</h3>
            <p>
              Same day, different years · {match.gap} minutes apart by local
              clock. Based on file dates.
            </p>
            <div className="row">
              <button onClick={() => pair(match.items)}>Compare years</button>
              {twins.length > 1 && (
                <button onClick={() => next((n) => n + 1)}>Next pairing</button>
              )}
            </div>
          </div>
          {match.items.map((i) => (
            <figure key={i.id}>
              <img alt={i.name} src={thumbUrl(i.device_id, i.id)} />
              <figcaption>{day(i)}</figcaption>
            </figure>
          ))}
        </article>
      )}
      <div className="cards">
        <article>
          Screenshots
          <b>
            {data.shots} · {formatBytes(data.space)}
          </b>
        </article>
        <article>
          Busiest month<b>{data.busy?.join(" · ")}</b>
        </article>
        <article>
          Import status
          <b>
            {newCount === null
              ? "Unknown"
              : items.length - newCount + " imported · " + newCount + " new"}
          </b>
        </article>
      </div>
      <article>
        <div className="row">
          <strong>Storage by</strong>
          {["Year", "Month", "Type"].map((p) => (
            <button key={p} aria-pressed={period === p} onClick={() => set(p)}>
              {p}
            </button>
          ))}
        </div>
        {data.bars.map(([key, value]) => (
          <div className="meter" key={key}>
            {key}
            <meter aria-label={key} max={counts.bytes || 1} value={value} />
            {formatBytes(value)}
          </div>
        ))}
      </article>
    </div>
  );
}

export function Albums({ albums, open, deviceId }) {
  return (
    <div className="dashboard">
      <div className="cards">
        {albums.map((a) => (
          <button key={a.folder} onClick={() => open(a.folder)}>
            <img loading="lazy" src={thumbUrl(deviceId, a.cover.id)} alt="" />
            {a.folder} · {a.items.length}
          </button>
        ))}
      </div>
    </div>
  );
}

function CompareItem({ item, deviceId, signal }) {
  const [zoom, scale] = useState(1),
    [info, set] = useState(null);
  useEffect(() => {
    if (item.kind === "video") return;
    const c = new AbortController();
    api(previewUrl(deviceId, item.id).replace(/preview$/, "info"), {
      signal: c.signal,
    })
      .then(set)
      .catch(() => {});
    return () => c.abort();
  }, [item, deviceId]);
  const w = info?.width || item.width,
    h = info?.height || item.height;
  return (
    <figure>
      <div className="compare-frame">
        {item.kind === "video" ? (
          <video preload="none" controls src={previewUrl(deviceId, item.id)} />
        ) : (
          <img
            alt={item.name}
            style={{
              width: zoom * 100 + "%",
              height: zoom * 100 + "%",
              maxWidth: "none",
            }}
            src={previewUrl(deviceId, item.id)}
          />
        )}
      </div>
      <figcaption>
        {item.name} · {day(item)} · {formatBytes(bytes(item))} ·{" "}
        {w && h ? w + " × " + h : "Resolution unknown"}
        {signal && <span> · Edge score {signal.sharpness}</span>}
      </figcaption>
      {item.kind !== "video" && (
        <button onClick={() => scale(zoom === 4 ? 1 : zoom * 2)}>
          Zoom {zoom}×
        </button>
      )}
    </figure>
  );
}
export function Compare({ items, deviceId, close, signals }) {
  const [wipe, show] = useState(false),
    [position, set] = useState(50);
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Compare"
      className="compare"
    >
      <div className="row compare-controls">
        <button onClick={close}>Close comparison</button>
        {items.every((i) => i.kind !== "video") && (
          <button aria-pressed={wipe} onClick={() => show(!wipe)}>
            {wipe ? "Side by side" : "Slide to compare"}
          </button>
        )}
      </div>
      {wipe ? (
        <div className="wipe" style={{ "--split": position + "%" }}>
          {items.map((i, n) => (
            <img
              key={i.id}
              alt={i.name}
              style={n ? { clipPath: "inset(0 0 0 var(--split))" } : {}}
              src={previewUrl(deviceId, i.id)}
            />
          ))}
          <span aria-hidden="true" />
          <input
            type="range"
            aria-label="Photo comparison divider"
            value={position}
            onChange={(e) => set(e.target.value)}
          />
        </div>
      ) : (
        items.map((i) => (
          <CompareItem
            key={i.id}
            item={i}
            deviceId={deviceId}
            signal={signals[i.id]}
          />
        ))
      )}
    </div>
  );
}
