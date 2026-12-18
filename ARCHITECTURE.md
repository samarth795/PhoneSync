# PhoneSync architecture

## Stack decision

Keeping your preferred stack — **FastAPI + pymobiledevice3 backend,
React/Vite + Tailwind frontend** — because pymobiledevice3 is the only
maintained way to speak lockdown/AFC from Python on Windows, and FastAPI's
async model matches its async API one-to-one.
The backend serves the built frontend at `http://127.0.0.1:8765` in the final
form, so it still runs with one command and no Electron/Tauri packaging tax.
A desktop wrapper can be added later without changing the API.

## Diagram

```text
┌──────────────────────────── PC (Windows first) ────────────────────────────┐
│                                                                            │
│  Browser UI (Stage B)            FastAPI backend (this stage)              │
│  React + Vite + Tailwind  ──►    ├─ /api/devices        detection + trust  │
│  frosted sidebar, grid,          ├─ /api/devices/events SSE plug/unplug    │
│  preview, floating save bar      ├─ /api/.../photos     DCIM listing       │
│                                  ├─ /api/.../thumb      (Stage B, RAM)     │
│  iPhone Safari (Stage D)  ──►    ├─ /api/.../save       (Stage C)          │
│  QR → http://PC-IP:8765/upload   └─ /upload             (Stage D)          │
│                                                                            │
│  Device layer (modular)                                                    │
│  ├─ IOSProvider      usbmux → lockdown (pair/trust) → AFC → /DCIM          │
│  ├─ MockIOSProvider  fake metadata for development/tests                   │
│  └─ AndroidProvider  stub today; ADB/MTP later, same interface             │
│                                                                            │
│  RAM only: metadata index, thumbnail/preview caches                   │
│  Disk only: photos the user explicitly saves/uploads + settings JSON       │
└──────────────────────────────────┬─────────────────────────────────────────┘
                                   │ USB cable
                    Apple Mobile Device Service (Windows) / usbmuxd
                                   │
                              iPhone (DCIM)
```

## Key decisions

1. **LAN-bound, loopback-privileged.** The server binds `0.0.0.0` for Wi-Fi
   upload, but middleware restricts non-loopback clients to `/upload` +
   `/api/upload/*` (token-checked, expiring, rate-limited). Library/save/
   delete/settings APIs are loopback-only and 403 from the network.
   (No accounts, no multi-user — just not an open door.)
2. **Nothing is cached on disk.** Listing reads AFC metadata; thumbnails
   prefer iOS's own `/PhotoData/Thumbnails/V2/DCIM/<folder>/<file>/5005.JPG`
   (about 50x less USB traffic than decoding originals) with a decode
   fallback, held in byte-budgeted in-memory LRUs. The only disk writes
   will be explicit saves/uploads and a small settings file.
3. **Live Photos are one item.** A still + same-folder, same-stem `.MOV`
   becomes one `live_photo` item with `companion_path`; saving copies
   still + video, still only, or video only, per the save dialog.
   Delete-after-save only deletes device files whose content was saved.
4. **Save jobs stream.** Originals are written chunk by chunk via AFC
   `pread` (never a whole video in RAM) to a `.part` file renamed on
   completion, so cancel/crash never leaves a corrupt "saved" file.
   One job per device; `delete_after` is never persisted in settings.
4. **Plug/unplug via SSE.** The backend polls usbmux every 2s and pushes
   changes over `/api/devices/events`; the UI badge updates without refresh,
   and the RAM index is dropped the moment a device disconnects.
5. **Trust is a first-class state**, not an error dump: `trust_required`
   and `locked` come back with the exact next step in plain English.
7. **Android seam.** Everything above the device layer talks to the
   `DeviceProvider` protocol (`list_devices` / `pair` / `list_media` /
   `read_file` / `stream_file` / `delete_file`).
   Android later means one new provider file, zero API/UI changes.

## Stage map — what works vs what is a stub

| Stage | Scope | Status |
|---|---|---|
| **A** | Backend: USB detection, Trust pairing, DCIM listing (HEIC/JPG/PNG/MOV, Live Photo grouping), SSE plug/unplug, mock device, tests | **Verified** on real iPhone 16 Pro Max (14,238 items) |
| B | React/Vite/Tailwind UI: frosted sidebar, virtualized grid grouped by date, lazy memory-only thumbnails, preview + arrow keys, dark/light/auto, accent `#0A84FF` | **Verified** on real iPhone over cable |
| C | Multi-select (click/shift/drag/all/by-date), floating save bar, save dialog (native folder picker, flat or Year/Month, Original/JPG/Both, Live Photo options), streamed originals, full-res HEIC→JPG, skip already-saved by name+size, rename on conflict, progress ring + cancel, optional delete-after-save behind confirmation, remembered settings | **Verified** on real iPhone (Samarth confirmed saving works) |
| D | Wi-Fi QR upload: one-session token + 6-digit code, LAN guard middleware, phone upload page with progress, live received list | **Built** — tests + screenshots; needs on-device Wi-Fi check |
| E | Full settings, filters/sort, EXIF panel, onboarding, shortcuts, app icon, Liquid Glass redesign, device by-year chart | **Built** |
| F | Packaging: PyInstaller spec + launcher, GitHub Actions Windows/macOS builds + Releases, landing page in `site/` | **Built** — unsigned until certificates; see `packaging/SIGNING.md` |
| Later | Android provider (ADB/MTP) behind the same interface | Stub file present, reports no devices |

## Honest limits to know now

- **AFC sees DCIM, not the Photos library.** Albums, favourites, edits and
  iCloud-only photos are not visible over AFC — “Albums/Recents” in the UI
  will be date/folder groupings of DCIM, labelled honestly. Photos set to
  “Optimise iPhone Storage” that are not downloaded to the phone will not
  appear until opened/downloaded on the phone.
- **Delete-from-phone (Stage C)** deletes the DCIM files over AFC. iOS may
  still show ghosts in Photos until it re-indexes, and it bypasses Recently
  Deleted — that is why it stays off by default behind a confirmation.
- **First DCIM scan** of a huge library takes a few seconds of metadata
  reads; paging after that is instant from the RAM index.
- **Wi-Fi upload is picker-only** (no library browsing), needs the same
  Wi-Fi (AP isolation can block it), and Safari may convert HEIC→JPG.
  Wireless lockdown pairing (`create_using_mobdev2`, after one USB pairing
  + `lockdown wifi-connections on`, with heartbeat handling) is feasible
  future work for cable-free library browsing.
- **Installers are unsigned** until code-signing certificates are bought;
  first-open warnings are documented honestly in the install READMEs.
