# PhoneSync


**Developed by Samarth Kapadia** · [GitHub](https://github.com/samarth795) · [LinkedIn](https://www.linkedin.com/in/samarth-kapadia-811807327/)
Local-first desktop app for browsing an iPhone's photos on your computer and
saving selected photos/videos to a folder — over USB, or cable-free over
Wi-Fi with a QR code. **Photos never leave your devices**: no account, no
cloud upload.

**Version 1.0 — complete product.** USB detection, Trust pairing, DCIM
listing and the photo grid are verified on a real iPhone 16 Pro Max with a
14,238-item library; multi-select saving is verified on-device. Wi-Fi QR
upload, full settings, EXIF info, onboarding and a Liquid Glass redesign
complete the v1. Windows/macOS installers are built by GitHub Actions
(see Download). Android is planned behind the same interface.

## Download (Windows / Mac app)

Grab the latest build from
[GitHub Releases](https://github.com/samarth795/PhoneSync/releases):
`PhoneSync-Windows.zip`, `PhoneSync-macOS.dmg` (Apple Silicon) or the Intel
macOS zip. Early builds are **unsigned**, so expect a first-open warning:

- **Windows:** also install Apple's free **Apple Devices** app (or iTunes)
  from the Microsoft Store for USB. SmartScreen: *More info → Run anyway*.
  Allow PhoneSync on **private** networks if the firewall asks.
- **macOS:** right-click `PhoneSync.app` → **Open** → Open (once). Allow
  incoming/local-network access when asked (needed for Wi-Fi upload).

Double-clicking the app starts the local server and opens PhoneSync in your
browser. Keep it running while you use it; quit to stop. Settings live in
`%APPDATA%\PhoneSync` (Windows) or `~/Library/Application Support/PhoneSync`
(macOS). Code-signing/notarization steps are documented in
`packaging/SIGNING.md`.

## Features

- **USB library browsing**: virtualized date-grouped grid (14k+ items),
  Live Photos, video preview with seeking, search, type/year filters, sort
- **Save your way**: multi-select (tap / shift-click / drag / by date),
  Original HEIC / JPG / Both, Live Photo options, flat or Year/Month
  folders, skip already-saved, rename on conflict, dates preserved,
  progress + cancel, optional delete-after-save (off by default)
- **Wi-Fi QR upload**: scan with the iPhone camera, pick photos in Safari,
  they land directly on your computer. One-session code, 30-min expiry,
  per-file + overall progress
- **Liquid Glass UI**: translucent floating panels, specular highlights,
  dark/light/auto, keyboard shortcuts (`S`, `Ctrl/⌘+A`, arrows, `?`)
- **EXIF info panel**, per-year library chart, full settings page,
  first-run onboarding

## Run it (one command)

### Windows (primary target)

1. Install **Python 3.11 or newer** from python.org. Tick
   “Add python.exe to PATH” during setup.
2. Install Apple's **Apple Devices** app (or iTunes) from the Microsoft Store.
   This provides the *Apple Mobile Device Service* that USB communication
   goes through. Without it, PhoneSync will report that the Apple device
   service is unreachable.
3. Double-click **`run.bat`** in File Explorer — or from a terminal in this
   folder:

   ```bat
   .\run.bat
   ```

   Note: double-clicking `run.bat` inside VS Code only opens it for editing.
   In VS Code, use **Terminal → New Terminal** and run `.\run.bat` there. If
   File Explorer also opens `.bat` files in VS Code, your `.bat` file
   association was changed; the terminal command above still works.

   The first run creates `.venv`, installs the exact dependencies from
   `requirements.txt`, and starts the backend. Later runs reuse the venv.
4. Open <http://127.0.0.1:8765> — the PhoneSync interface — and plug in the
   iPhone with a cable. Unlock the phone and tap **Trust** if it asks; if
   the app shows "Trust needed", click **Start pairing** and tap Trust.
5. Your library appears as a date-grouped grid. Click any photo for a
   full-size preview; arrow keys move between items, Esc closes. Videos
   play in the preview with seeking.
6. Or skip the cable: open **Wi-Fi Upload**, start a session, and scan the
   QR code with your iPhone camera (same Wi-Fi). Pick photos in Safari and
   they upload straight to the chosen folder. macOS may ask to allow
   incoming connections; on Windows allow PhoneSync/Python on **private**
   networks in the firewall prompt.
7. To save: click **Select**, tap photos (shift-click for a range, drag
   across tiles, or use Select all / per-date select), then **Save**.
   Choose the destination folder (Browse opens the native picker), folder
   structure (one folder or Year/Month), and photo format — Original
   HEIC, converted JPG, or Both. Live Photos can save still + video,
   still only, or video only. Already-saved files are skipped by name +
   size; progress, cancel and a completion summary are built in. Your
   last folder and options are remembered in `settings.json`.
   "Delete from iPhone after saving" is off by default and needs an
   explicit confirmation — deleted files bypass Recently Deleted.

### macOS / Linux

```bash
./run.sh
```

macOS needs nothing extra. Linux needs the `usbmuxd` package installed and
running (`sudo systemctl start usbmuxd` on most distros).

### No cable handy? Mock mode

```bat
run-mock.bat
```

```bash
./run-mock.sh
```

Mock mode (`PHONESYNC_MOCK=1`) serves a clearly labelled fake iPhone with
240 metadata items so the API — and later the UI — can be developed and
tested without a phone. It never reads a real device.

## Exact dependency installs (if you prefer doing it manually)

```bat
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m backend.app
```

`requirements.txt` is:

```text
fastapi>=0.115,<1.0
uvicorn[standard]>=0.32,<1.0
pymobiledevice3>=10.0,<12.0
Pillow>=10.0,<14.0
pillow-heif>=0.18,<2.0
python-multipart>=0.0.9,<1.0
```

The React/Vite/Tailwind interface ships pre-built in `frontend/dist`, so
Node is not required to run PhoneSync. To rebuild it after UI changes:
`cd frontend && npm install && npm run build`.

## API

| Endpoint | What it does |
|---|---|
| `GET /api/health` | App + stage + mock-mode flag |
| `GET /api/devices` | Detect iPhones over USB; reports `connected`, `trust_required`, `locked`, or `unavailable` with a plain-English next step |
| `POST /api/devices/{id}/pair` | Start pairing — the phone shows **Trust This Computer?**; waits up to 90s for the tap |
| `GET /api/devices/{id}/photos?offset=&limit=&kind=&refresh=` | Page through DCIM metadata, newest first. `kind` is `photo`, `video`, or `live_photo`. Live Photo pairs are one item with a `companion_path`. |
| `GET /api/devices/events` | Server-sent events when devices plug/unplug or change trust state |
| `GET /api/devices/{id}/photos/{item_id}/thumbnail?size=` | JPEG thumbnail. Fast path reads iOS's own thumbnail from `/PhotoData/Thumbnails/V2/DCIM/.../5005.JPG`; fallback decodes the original. RAM-cached only. |
| `GET /api/devices/{id}/photos/{item_id}/preview` | Full-size still as JPEG (max 2048px, HEIC decoded), or the video streamed with HTTP Range support for seeking |
| `POST /api/devices/{id}/save` | Start a save job: `{item_ids, destination, structure: flat\|year_month, format: original\|jpg\|both, live_photo: both\|still\|video, skip_existing, delete_after}`. Streams originals chunk by chunk; HEIC→JPG at full resolution, quality 92. |
| `GET /api/save-jobs/{job_id}` | Job progress: state, counts, bytes, current file, errors |
| `POST /api/save-jobs/{job_id}/cancel` | Cancel a running save (partial file is removed) |
| `GET /api/settings` | Remembered save folder/options + suggested `~/Pictures/PhoneSync` |
| `POST /api/pick-folder` | Native OS folder dialog (osascript / WinForms / zenity / tkinter) |
| `POST /api/open-folder` | Open a folder in Finder/Explorer after saving |
| `POST /api/settings` | Update remembered defaults (folder/structure/format/theme/thumbnail size) |
| `GET /api/devices/{id}/photos/{item_id}/info` | EXIF info (camera, lens, dimensions; location presence only) |
| `POST /api/upload-session` | Start Wi-Fi upload session (loopback only): QR URL + 6-digit code, 30-min expiry |
| `GET /api/upload-session` | Session status + live received-files list (loopback only) |
| `DELETE /api/upload-session` | Revoke the upload session (loopback only) |
| `GET /api/upload/session-info` | Phone page: computer name/destination/expiry (token required) |
| `POST /api/upload/files` | Phone uploads one file (token required, streamed, sanitized, skip/rename) |

Example photo item:

```json
{
  "id": "9f2c…",
  "device_id": "ios:00008140-…",
  "name": "IMG_4021.HEIC",
  "path": "/DCIM/102APPLE/IMG_4021.HEIC",
  "folder": "/DCIM/102APPLE",
  "kind": "live_photo",
  "extension": "heic",
  "size_bytes": 3412345,
  "modified_at": "2026-12-18T09:41:22+00:00",
  "companion_path": "/DCIM/102APPLE/IMG_4021.MOV",
  "companion_size_bytes": 5123456
}
```

## Security model (LAN exposure)

The server binds `0.0.0.0` so an iPhone on the same Wi-Fi can reach the
upload page. A middleware restricts **non-loopback clients to `/upload` and
`/api/upload/*` only** — the library, save, delete and settings APIs return
403 from the network, always. Upload endpoints require a one-session
128-bit token (in the QR URL) or the 6-digit manual code; sessions expire
in 30 minutes, a new session revokes the old, and wrong-code attempts are
rate-limited per IP with lockout. Uploads are extension-allowlisted
(images/videos), filename-sanitized, size-capped (20 GB/file), and written
via `.part` + rename with skip-if-same-name+size / rename-on-conflict.

Honest Wi-Fi limits: phone and computer must share a Wi-Fi network (some
routers' AP/client isolation blocks device-to-device traffic), Safari may
convert HEIC to JPG in the picker (use USB for originals), and there is no
library browsing over Wi-Fi — the picker only. Wireless lockdown pairing
(full library without cable) is feasible via pymobiledevice3
`create_using_mobdev2` after one USB pairing + enabling Wi-Fi connections,
but needs heartbeat handling and discovery work; it is documented as a
future feature, not shipped half-working.

## Privacy / no-cache rule

Listing reads **metadata only** (name, path, size, date) over AFC. The
metadata index, thumbnails and previews live in RAM only (byte-budgeted
LRU caches) and are dropped the moment the phone unplugs. Nothing is
written to disk until you explicitly save. Saved files keep the photo's
original date as their file timestamp.

## Project structure

```text
phonesync/
├─ run.bat / run.sh            one-command start (venv + deps + server)
├─ run-mock.bat / run-mock.sh  same, with the fake iPhone
├─ requirements.txt            exact backend dependencies
├─ requirements-dev.txt        + pytest/httpx for tests
├─ ARCHITECTURE.md             design, stage map, what is real vs stub
├─ ROADMAP.md                  product plan + browser/app strategy
├─ assets/                     app icon (svg/png/ico/icns)
├─ packaging/                  PyInstaller spec, launcher, install READMEs, SIGNING.md
├─ .github/workflows/          CI + Windows/macOS release builds
├─ site/                       landing page for Cloudflare Pages (not auto-deployed)
├─ frontend/                   React + Vite + Tailwind UI (dist/ pre-built)
│  └─ src/                     App, virtualized grid, preview
├─ backend/
│  ├─ app.py                   FastAPI routes + SSE device events + serves UI
│  ├─ media_service.py         thumbnails/previews, RAM-only LRU caches
│  ├─ save_service.py          save jobs: stream/convert/skip/cancel/delete
│  ├─ upload_service.py        Wi-Fi sessions, token auth, safe receiving
│  ├─ photo_info.py            EXIF info (location presence only)
│  ├─ settings_store.py        remembered save options (settings.json)
│  ├─ folder_picker.py         native OS folder dialog
│  ├─ config.py                host/port/mock settings from env
│  ├─ models.py                DeviceInfo / MediaItem / MediaPage
│  ├─ errors.py                user-facing DeviceError
│  └─ devices/
│     ├─ base.py               DeviceProvider protocol (Android seam)
│     ├─ registry.py           provider routing + RAM metadata index
│     ├─ media.py              classification + Live Photo grouping
│     ├─ ios.py                real iPhone provider (usbmux/lockdown/AFC)
│     ├─ mock.py               deterministic fake iPhone for development
│     └─ android.py            explicit stub — reports no devices yet
└─ tests/                      grouping + mock API tests
```

## Tests

```bat
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -q
```

## Troubleshooting

- **“Apple device service is unreachable” (Windows):** install/repair the
  Apple Devices app or iTunes, then check the *Apple Mobile Device Service*
  is running in `services.msc`.
- **Phone shows as `trust_required`:** unlock it, keep it awake, click
  **Start pairing**, tap **Trust**, enter the passcode if asked.
- **Wi-Fi upload page won't load on the iPhone:** same Wi-Fi on both
  devices, session still active (30 min), firewall allowed on private
  networks (Windows) / incoming connections allowed (macOS). Some guest
  networks and routers block device-to-device traffic (AP isolation) —
  try your main Wi-Fi.
- **Tapped “Don't Trust” once:** on the iPhone, Settings → General →
  Transfer or Reset iPhone → Reset → Reset Location & Privacy, then replug.
- **No device at all:** try another cable/port, unlock the phone, and check
  it appears in the Apple Devices app / Finder / `pymobiledevice3 usbmux list`.
