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

### C — Save / download ✅ built 2026-12-18 (needs on-device save check)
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

### D — Wi-Fi mode
- QR code + local URL; iPhone Safari upload page (multi-select, progress)
- One-session code in the QR so random devices on the Wi-Fi cannot upload
- Investigate wireless lockdown pairing after one USB pairing

### E — Polish + settings
- Settings page: save folder, structure, format defaults, theme
- Filters: year, media type, size; sort options; EXIF info in preview
- Keyboard shortcuts, empty/error states, onboarding first-run guide
- App icon, name check (PhoneSync is a working name), landing page

### F — Public release
- GitHub repo (public) + Releases; landing page on Cloudflare Pages
- Signed installers, auto-update check, opt-in crash reports
- Privacy page: photos never leave the user's devices; no accounts
- Android support via the existing provider seam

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
