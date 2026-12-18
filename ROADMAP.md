# PhoneSync product roadmap

Goal (2026-12-18): turn the working cable prototype into a proper product
many people can use. Stage B grid is verified working on a real iPhone.

## Architecture truth

A Cloudflare Worker / public website **cannot** talk to an iPhone over USB.
The phone is plugged into the user's computer, so the transfer engine must
run on that computer. Cloud is only for distribution and support:

```
User's computer (the product)
  PhoneSync desktop app
    ├─ local backend (FastAPI + pymobiledevice3): USB, thumbnails, saving
    └─ UI (React): grid, preview, selection, settings
  iPhone ──USB──► app          (photos never leave the user's devices)
  iPhone ──Wi-Fi QR upload──► app   (Stage D, same local network)

Cloud (distribution only)
  GitHub repo: source, issues, Releases with Windows/macOS installers
  Cloudflare Pages: landing page + download buttons + docs
  Cloudflare Worker (optional, later): feedback form, update check,
    private download counts for the owner only. Never photo data.
```

Packaging path: PyInstaller-packaged backend + Tauri shell (small, native
feel) producing a Windows `.exe` installer and macOS `.dmg`. Code signing /
notarization comes before public promotion (unsigned apps scare users with
SmartScreen/Gatekeeper warnings).

## Stages

### C — Save / download ✅ verified on real iPhone 2026-12-18
- Multi-select: click, shift-click, drag-select, select all, select by date
- Floating selection bar: "12 selected · 84 MB · Save"
- Save dialog options:
  - Destination folder (remembered), flat or Year/Month folders
  - Format: Original (HEIC as-is) / Convert HEIC→JPG / JPG+original both
  - Live Photos: save still + video, still only, or video only
  - Videos: original MOV/MP4 (no re-encode)
  - Skip already-saved (name + size), rename on conflict
  - Keep original dates (file timestamps from photo date)
- Per-file + overall progress, cancel, summary (saved/skipped/failed)
- Optional delete-from-phone after saving: off by default, confirmation,
  with the AFC ghost-file warning

### D — Wi-Fi mode ✅ built 2026-12-18 (needs on-device Wi-Fi check)
- QR code + local URL; iPhone Safari upload page (multi-select, progress)
- One-session 128-bit token + 6-digit code, 30-min expiry, rate limiting
- LAN guard: library APIs are loopback-only, never network-exposed
- Wireless lockdown pairing investigated: feasible via
  `create_using_mobdev2` after USB pairing, future feature (heartbeat +
  discovery work), not shipped half-working

### E — Polish + settings ✅ built 2026-12-18
- Full settings page, filters (type/year/sort/search), EXIF info panel
- Keyboard shortcuts, onboarding, app icon set, Liquid Glass redesign
- Device page by-year chart; empty/error/disconnected states reviewed

### F — Public release 🔶 in place, signing pending
- GitHub repo (public) ✅ + Actions Windows/macOS builds → Releases ✅
- Landing page in `site/` ready for Cloudflare Pages (deploy = owner call)
- Remaining: code signing/notarization (packaging/SIGNING.md),
  auto-update check, opt-in crash reports, name/trademark check
- Android support via the existing provider seam (stub, honest in UI)

## UI quality bar

Apple Photos is the reference: frosted sidebar/toolbar, accent #0A84FF,
rounded tiles, spring-like selection, skeleton loaders, dark/light/auto.
Every screen gets: loading, empty, error and disconnected states.

## Browser question (2026-12-18)

Samarth wants a browser presence too. The honest options:

1. **Desktop app (main product)** — full library browsing over USB, saving,
   formats. This is the only way to browse the whole iPhone library.
2. **Browser UI + tiny local helper** — the same UI served by the local app
   (already how Stage B works: localhost in the browser). A public HTTPS
   page talking to a localhost helper hits browser private-network
   restrictions, so the UI stays served locally; the public site is the
   landing/download page.
3. **Pure-browser transfer tool (later, funnel)** — a web page where the
   iPhone user picks photos with the iOS picker and sends them peer-to-peer
   (WebRTC + QR pairing, Worker only for signaling) to their computer.
   No install, but cannot browse the full library or select-all 14k items.

Recommendation: app first (Stages C–F), landing page on Cloudflare Pages,
browser transfer tool as a later growth funnel.
