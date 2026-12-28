# PhoneSync v1.2.0 engineering report

Branch `codex/finish-premium-polish` starts at `2b5c492a1e5cd7935056959f17d218d7e46e1fc0` on main, v1.1.1. Released as v1.2.0 after native bundle assembly and live download verification; real-device testing remains pending.

## What changed

- **Cleanup** — `backend/analysis.py`, `frontend/src/analysis.js` and `components/Library.jsx` analyze still thumbnails locally in cancellable batches, with two analysis slots. Compare, zoom, review dimensions and dates, or select all but the sharpest before reviewing save and optional deletion. No automatic deletion. Time Twins pairs different years on the same calendar day by closest local clock time using file dates. Drag the divider to compare.
- **Recovery** — `backend/journal.py`, `transfers.py`, `save_service.py`, `upload_service.py` and `TransferCenter.jsx` keep local SQLite checkpoints and destination receipts. Rehearse filenames, paths, conflicts and estimated space before saving. Review deletion separately. Verified sibling staging files publish exclusively. A prior import requires a matching source hash before it can authorize deletion. Activity offers resume, retry, summary, open folder and discard. A retry preserves numbering and options and always disables deletion.
- **Undo** — `actions.js`, `Notices.jsx`, `App.jsx` and Settings offer time-limited undo for supported collection, selection, filter, settings and history changes. Cancelled transfers can resume through Activity. Discard hides a journal record without touching media. Phone deletion is irreversible. The app has no post-save file move or rename command.
- **Sharing** — `direct_share.py`, `share_service.py`, `SendDialog.jsx` and `UploadPage.jsx` grant an active phone session selected originals, optional motion files or randomized JPGs stripped of embedded metadata. Selection survives starting a session. Original downloads support ranges and check the source and session. Private exports are stills only, capped at 12 and 64 MiB of encoded copies. Visible content can still reveal personal information.
- **Existing features and design** — Clearer USB states, reduced diagnostic identifiers, transfer counters, focus handling, accessible notifications and responsive comparison and review panels. The grid stays crisp with floating controls. `thumbnails.js` shares one visibility observer and defers requests by 55 ms. Transfer and sharing dialogs load on demand.
- **Website** — `site/index.html` pairs a large headline and blue Windows and dark Mac buttons with an interactive summer/winter mountain illustration. Includes a synthetic dashboard, light and dark themes, first-open guidance, FAQ, proxy-backed coffee QR and one developer credit. Deployment scripts include both WebP assets. The direct download URLs are cache-busted for v1.2.0 and verified live after publishing.
- **Packaging** — `packaging/build_bundles.py`, `launcher.py`, `phonesync.spec` and requirements guard pywin32 312 for CPython 3.12 x64, win32security, win32api, pythoncom, pywintypes, DLLs, .pth/bootstrap, colorama and target dependencies. Keep DLL search handles alive. The portable builder checks wheel metadata against target markers and retains packages. Mac requires ioregistry and apple-compress, executable permissions and ad-hoc signing. No paid Apple or Microsoft signing required.

## Limits and safety

Similarity compares a 64-bit horizontal difference hash against up to 48 recent group anchors within 90 seconds. Maximum distances are 7 bits, 24 per mean RGB channel and 0.07 in aspect ratio. Contrast below 14 is inconclusive. A four-neighbor Laplacian variance below 28 at 160 square pixels suggests softness. Intentional blur, compression and edits affect results. Unreadable thumbnails, tiny images, video and motion components are excluded. USB covers available DCIM files. Local favorites and collections do not modify Apple Photos.

Recovery is automatic checkpointing with user-initiated file retries. A partial file restarts from zero. A hard process kill can leave hidden staging files. POSIX destinations must support hard links for exclusive publication. Changed or missing USB sources may require a fresh selection. For Wi-Fi, stop the previous session, resume in Activity and reselect originals in Safari. Browser access cannot survive a restart. Matching uses sanitized name and size, so choose carefully when names collide. Rehearsal is an estimate and the destination can change. Large downloads use browser progress. Use a trusted private LAN because local HTTP is unencrypted. The journal contains local names, paths, device keys and hashes. Treat exported summaries as private. No personal photos, payment ID or credentials were added to the repository, public website or report. Only synthetic media was used in tests. The coffee QR stays behind the existing proxy.

## Validation

Commands from the repository root on Linux, with Python 3.12, Chromium and Playwright installed in isolated test directories.

```sh
HOME=/tmp/testhome /tmp/env/bin/python -m pytest -q
(cd frontend && node --test *.test.js && npm run build)
/tmp/env/bin/ruff check --select F,E9 backend tests/test_recovery.py packaging/{inspect_targets,build_bundles}.py
PATH=/tmp/env/bin:$PATH NODE_PATH=/tmp/ui/node_modules bash tests/browser/mock.sh
/tmp/env/bin/pip download --only-binary=:all: --platform win_amd64 --python-version 312 --implementation cp --abi cp312 --no-deps pywin32==312 colorama av lzfse -d /tmp/wincheck
/tmp/env/bin/pip download --only-binary=:all: --platform macosx_11_0_arm64 --python-version 312 --implementation cp --abi cp312 --no-deps ioregistry apple-compress -d /tmp/maccheck
/tmp/env/bin/python packaging/inspect_targets.py /tmp/wincheck /tmp/maccheck
HOME=/tmp/psnative /tmp/env/bin/python packaging/build_bundles.py win
HOME=/tmp/psnative /tmp/env/bin/python packaging/build_bundles.py mac
```

99 Python tests passed with one Starlette TestClient deprecation warning. Six Node tests, Vite build, lint, browser suite and platform wheel inspection passed. LAN tests reject remote desktop operations and invalid or expired grants. Recovery tests cover disk full, new manager, collisions and no overwrite. Browser checks include connected, locked, trust, unavailable and failed scans, grid, search, selection, comparison, cleanup cancellation, save, Activity, settings, insights, QR-token and code access, sharing, upload, clipboard, phone heartbeat isolation and Turn off. The site passed 320, 390, 768, 1024 and 1440 px in both themes. Launcher reuse and restart ran in tests. A separate mock process on port 18767 received one POST /api/heartbeat and exited after 123 seconds from startup.

Both native build commands stopped before assembly because py-win.tar.gz and py-mac.tar.gz were absent. Cross-target inspection checked platform-specific wheels and staged app files. Full dependency closure, executable behavior, signing, final installer contents and native device access remain unverified.

### 14,238-item mock library

Single before and after Chromium runs at 1360 × 900, 60 scroll steps. Browser request counts include cancellations. The JavaScript scheduler limit is four. Timings vary across runs and include machine and cache effects.

| Metric | main | Branch |
|---|---:|---:|
| Initial JS bytes | 293,441 | 300,873 |
| CSS bytes | 62,604 | 66,470 |
| List request | 845 ms | 420 ms |
| Median / p95 frame | 35.9 / 77.1 ms | 18.5 / 39.3 ms |
| Mounted tiles | 53 | 46 |
| Peak outstanding thumbnail requests | 12 | 4 |
| Search | 129 ms | 48 ms |
| Preview | 410 ms | 400 ms |

### Samarth’s native release checklist

1. Assemble both bundles with complete wheelhouses. Inspect staged and final contents for required modules, private files and secrets. Confirm executable bits and ad-hoc signature on Mac.
2. On Windows x64 install Apple Devices, review SmartScreen, launch twice, connect a data cable, unlock and trust, check the count, unplug and reconnect. Exercise failed scans.
3. On Apple Silicon open the DMG, drag to Applications, right-click Open and inspect first-open prompts. Verify USB detection.
4. With disposable iPhone fixtures inspect HEIC rotation, private JPG metadata, Live Photo still and MOV, long video seeking, dates, naming, conflicts, cancellation, unplug and restart. Compare hashes before testing explicit deletion.
5. In iPhone Safari on a trusted LAN test QR and code, multiple uploads, disconnect and reselect, text exchange, both sharing directions, large downloads, expiry and revocation.
6. Close desktop tabs and verify exit after roughly two minutes when idle. Repeat with active jobs and Wi-Fi, then stop them. Check Turn off and relaunch in Task Manager and Activity Monitor for orphan Python or PhoneSync processes.
