PhoneSync v1.2.0 for Mac (Apple Silicon) — Developed by Samarth Kapadia
==================================================

INSTALL
1. Open PhoneSync.dmg.
2. Drag PhoneSync into the Applications folder.
   Do not open it from the DMG or Downloads.
   (Zip version: unzip and drag PhoneSync.app to Applications.)

FIRST OPEN (one time only)
PhoneSync is not notarized by Apple, so macOS will say it
"cannot verify" the app the first time. That is expected.

1. Open PhoneSync from Applications once. Click Done on the warning
   (not Move to Trash). Right-click -> Open no longer bypasses this
   on macOS 15 or later.
2. Open System Settings -> Privacy & Security.
3. Scroll down to Security and click "Open Anyway" next to PhoneSync.
4. Click Open Anyway again if asked, enter your Mac password /
   Touch ID, then click Open. The Open Anyway button shows for about
   an hour after step 1; if it is gone, repeat step 1.

PhoneSync then opens in your browser automatically. Later opens are normal.

If "Open Anyway" does not appear, open Terminal, paste this, press Enter,
then open PhoneSync from Applications:

  xattr -dr com.apple.quarantine /Applications/PhoneSync.app

If macOS says the app is "damaged", delete it and download a fresh copy
from getphonesync.pages.dev.

USE
Plug in your iPhone, unlock it, tap Trust — or open Wi-Fi Upload and scan
the QR code with your iPhone camera (same Wi-Fi). If macOS asks about
local network access / incoming connections, click Allow (needed for
Wi-Fi upload).

Your photos never leave your devices. No account, no cloud upload.
Settings: ~/Library/Application Support/PhoneSync
Website: https://getphonesync.pages.dev
