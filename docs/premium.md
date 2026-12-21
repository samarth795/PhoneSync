## PhoneSync 1.1.0 review

Based on main d9219c3221d7dfb942bdd466f1168957d0a1847f (v1.0.1 commit, embedded version 1.0.0). The private 1.0.3 code was unavailable. This branch independently restores missing behavior. No binaries were released.

![Device storage breakdown using synthetic media](mock-insights.png)

### Changes by file

- **Design** — frontend/src/index.css adds glass, focus, spacing, motion and responsive rules. focus.js manages modal focus. App.jsx restores device states, navigation, selection and desktop heartbeat. main.jsx splits routes.
- **Performance** — VirtualGrid.jsx binary searches visible rows and memoizes tiles. thumbnails.js limits visible fetches to four with abort, deduplication and transient retries. lib.js reuses date formatters. backend/devices/registry.py indexes IDs and invalidates media on rescan. media_service.py closes redundant coroutines and caps still reads. devices/mock.py adds configurable counts and synthetic video covers.
- **Library** — library.js and components/Library.jsx implement local filters, favourites, collections, cleanup, comparison, import activity and insights. Preview.jsx adds pan, zoom, motion, slideshow and import information. SaveDialog.jsx adds export presets, recent paths and job summaries. SettingsPage.jsx adds search and full paths.
- **Backend** — app.py adds desktop controls, origin checks, Windows folder handling, motion ranges, upload limits and streaming duplicate digests. idle_shutdown.py handles instance ownership and idle exit. models.py, photo_info.py and diagnostics.py add response fields, shutter and version. save_service.py records retry IDs and caps retained jobs. Existing checksums remain mandatory.
- **Sharing** — share_service.py, upload_service.py, SharePanel.jsx, UploadPage.jsx and WifiUpload.jsx add session messages, drag and drop, recent phone activity and reconnect handling. Starting a fresh session resets stale lockouts. A valid QR token can reconnect during lockout. During cooldown six-digit checks run one at a time per address with a one-second delay. Current codes and QR tokens still work. Stale credentials from the last 64 sessions are recognized in memory.
- **Packaging** — packaging/launcher.py uses the shared server and fixes Mac dialog escaping. build_bundles.py updates version metadata. Both platform READMEs clarify first use or exit. Existing ad-hoc Mac signing and unsigned Windows packaging remain.
- **Website** — site/index.html updates hero copy, typography, mobile controls, metadata and unsigned instructions. Existing coffee proxy and direct installer URLs remain. Existing deployment screenshot assets are absent from this checkout.
- **Tests** — tests/test_premium.py, test_upload.py, test_backend_features.py and frontend/library.test.js cover timer, LAN restrictions, motion, hashes, history, reconnect, version, candidates and filters. frontend/dist contains the rebuilt bundled UI used by source launchers.

### Reproduce

Use Python 3.12 and Node 22. From the repository root run `cd frontend`, `npm ci`, `npm run build`, then `cd ..`. On Windows run `run-mock.bat` or `run.bat`. On Mac run `bash run-mock.sh` or `bash run.sh`. Open http://127.0.0.1:8765. Set PHONESYNC_MOCK_COUNT=14238 before mock startup for scale testing. For USB install Apple Devices on Windows, unlock and trust the computer. Allow Wi-Fi only on private networks. Windows SmartScreen offers More info → Run anyway. On Mac right-click → Open for a trusted build.

### Desktop lifecycle follow-up

Settings → Shutdown controls automatic exit. The default is on. Desktop tabs renew an 18-second heartbeat. The phone page never renews it. An active Wi-Fi session, save or upload defers idle exit. Turn off ends sharing after confirmation and asks the user to finish or cancel an active transfer first. The OS releases the listener on exit. No PID or heartbeat files are required.

The follow-up browser run used a 14,238-item mock library. It checked selection and the save dialog from On This Day, Largest files and Shuffle, the Device dashboard, Screenshots, theme switching, settings persistence, folder error feedback, a manual phone connection, both clipboard directions, visibility of a shared file, absence of phone heartbeats and shutdown through Settings. The packaged Python entry point was tested twice on one port with browser opens recorded. Windows and macOS native launchers still need device testing.

Follow-up verification passed 87 Python tests with one dependency deprecation warning, 3 frontend tests and the production build. The initial results below are retained as a baseline.

### Initial Linux verification

- `python -m pytest -q` with requirements-dev installed and temporary HOME — 81 passed in 7.16s, one FastAPI TestClient dependency deprecation warning.
- `node --test frontend/library.test.js` — 2 passed. `cd frontend && npm run build` — passed. Entry JS 370.92 → 292.70 kB (gzip 111.57 → 91.56), CSS 58.75 → 60.64 kB. Secondary JS loads separately.
- `PHONESYNC_MOCK=1 PHONESYNC_MOCK_COUNT=14238 python -m backend.app` and headless Chromium at 1360×900. A synthetic 28-frame scroll jumping 800 pixels per frame ended with 60 mounted tiles, median frame interval 16.5 ms and p95 21.6 ms. This short sample cannot predict USB performance.
- Checked desktop light and narrow dark layouts, preview information, comparison and Escape, selection, save dialog, insights, cleanup, local collection creation, filter persistence, settings, Wi-Fi, 390px phone code entry and sharing controls. Second launch exited while the original stayed available. Turn off stopped the process. Idle threshold tested with a simulated clock and a separate Linux process that exited 121 seconds after its last heartbeat. Both live installer URLs returned HTTP 200 to HEAD. No installer execution.

### Remaining work and risks

- No reliable blur, burst or similarity classification from AFC metadata. Exact groups require a manual scan. Cleanup requires saving before deletion. Verify deletion only with disposable backed-up media. AFC skips Recently Deleted and may leave Photos ghosts.
- No direct USB preview-to-phone share, undo toast system, automatic restart recovery, complete transfer manifest or new installer icons. Activity retains 20 observed terminal summaries per browser/device. Retry opens a fresh dialog. Interrupted browser sessions may lack a summary. EXIF search uses inspected items. Collections and paths are browser-local. Clear site data to remove them.
- First 20,000 library items only. Large stills above 96 MiB require original export. Mock videos are synthetic bytes. LAN HTTP is local and unencrypted. Validate HEIC fidelity, real Live Photo codecs, unplug/replug, locked/trust states, background browser throttling, firewall prompts, Safari transfers, long Windows paths, Mac permissions, startup dialogs and packaged single-instance behavior on real hardware.
- Full contrast, screen reader, responsive and performance audits across every state remain open. No claim of complete parity with unpublished 1.0.3 or production readiness.
