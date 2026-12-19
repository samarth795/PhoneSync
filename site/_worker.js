// PhoneSync site worker (getphonesync.pages.dev)
// - /api/coffee-qr?amount=NNN  proxies ToolsForAll's coffee QR endpoint
//   server-side, so the UPI id never appears in this site or the app.
// - /download/<file>           serves software bundles stored as parts in
//   Workers KV (R2 is not enabled on this account; KV values cap at 25MiB,
//   so bundles are split into 20MiB parts and streamed back together).
// - PUT /api/upload-part       one-time bundle upload, guarded by the
//   UPLOAD_SECRET env var (removed after publishing a release).
// Everything else: static assets.

const DOWNLOADS = {
  "PhoneSync-Setup.exe": "application/octet-stream",
  "PhoneSync-Windows.zip": "application/zip",
  "PhoneSync.dmg": "application/octet-stream",
  "PhoneSync-macOS.zip": "application/zip",
};

export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/api/coffee-qr") {
      const amount = url.searchParams.get("amount") || "";
      if (!/^\d{1,6}$/.test(amount)) {
        return Response.json({ error: "Bad amount" }, { status: 400 });
      }
      const upstream = await fetch(
        `https://toolsforall.pages.dev/api/coffee-qr?amt=${amount}`,
        { headers: { accept: "image/svg+xml" } },
      );
      if (!upstream.ok) {
        return Response.json({ error: "Coffee QR unavailable" }, { status: 502 });
      }
      return new Response(upstream.body, {
        headers: {
          "content-type": "image/svg+xml; charset=utf-8",
          "cache-control": "public, max-age=3600",
          "access-control-allow-origin": "*",
        },
      });
    }

    if (url.pathname.startsWith("/download/")) {
      const name = decodeURIComponent(url.pathname.slice("/download/".length));
      if (!(name in DOWNLOADS) || !env.DOWNLOADS_KV) {
        return new Response("Not found", { status: 404 });
      }
      const manifest = await env.DOWNLOADS_KV.get(`manifest:${name}`, "json");
      if (!manifest) return new Response("Not found", { status: 404 });
      const headers = new Headers();
      headers.set("content-type", DOWNLOADS[name]);
      headers.set("content-disposition", `attachment; filename="${name}"`);
      headers.set("accept-ranges", "bytes");
      headers.set("cache-control", "public, max-age=300");

      let start = 0;
      let end = manifest.size - 1;
      const range = request.headers.get("range");
      const match = range && /^bytes=(\d*)-(\d*)$/.exec(range.trim());
      if (match && (match[1] !== "" || match[2] !== "")) {
        if (match[1] === "") start = Math.max(0, manifest.size - Number(match[2]));
        else {
          start = Number(match[1]);
          if (match[2] !== "") end = Math.min(end, Number(match[2]));
        }
        if (start > end) {
          headers.set("content-range", `bytes */${manifest.size}`);
          return new Response(null, { status: 416, headers });
        }
        headers.set("content-range", `bytes ${start}-${end}/${manifest.size}`);
      }
      headers.set("content-length", String(end - start + 1));
      if (request.method === "HEAD") {
        return new Response(null, { status: match ? 206 : 200, headers });
      }
      const kv = env.DOWNLOADS_KV;
      const partSize = manifest.partSize;
      let partIndex = Math.floor(start / partSize);
      let offsetInPart = start % partSize;
      let remaining = end - start + 1;
      const stream = new ReadableStream({
        async pull(controller) {
          if (remaining <= 0) { controller.close(); return; }
          const buf = await kv.get(`part:${name}:${partIndex}`, "arrayBuffer");
          if (!buf) { controller.error(new Error("missing part")); return; }
          const slice = new Uint8Array(buf, offsetInPart,
            Math.min(buf.byteLength - offsetInPart, remaining));
          controller.enqueue(slice);
          remaining -= slice.byteLength;
          partIndex += 1;
          offsetInPart = 0;
          if (remaining <= 0) controller.close();
        },
      });
      return new Response(stream, { status: match ? 206 : 200, headers });
    }

    if (url.pathname === "/api/upload-part" && request.method === "PUT") {
      const secret = env.UPLOAD_SECRET;
      if (!secret || request.headers.get("x-upload-secret") !== secret) {
        return new Response("Forbidden", { status: 403 });
      }
      const name = url.searchParams.get("name") || "";
      if (!(name in DOWNLOADS) || !env.DOWNLOADS_KV) {
        return new Response("Bad name", { status: 400 });
      }
      if (url.searchParams.get("manifest") === "1") {
        const body = await request.text();
        await env.DOWNLOADS_KV.put(`manifest:${name}`, body);
        return Response.json({ ok: true, manifest: name });
      }
      const index = url.searchParams.get("index") || "";
      if (!/^\d+$/.test(index)) return new Response("Bad index", { status: 400 });
      const buf = await request.arrayBuffer();
      await env.DOWNLOADS_KV.put(`part:${name}:${index}`, buf);
      return Response.json({ ok: true, name, index: Number(index), size: buf.byteLength });
    }

    return env.ASSETS.fetch(request);
  },
};
