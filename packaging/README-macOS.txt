PhoneSync for Mac (Apple Silicon) — Developed by Samarth Kapadia
==================================================

1. Open PhoneSync.dmg and drag PhoneSync into the Applications folder.
   (Zip version: unzip and drag PhoneSync.app to Applications.)
2. First open: right-click PhoneSync -> Open -> Open. macOS warns because
   the app is not notarized; one time only, expected.
   If macOS says the app is "damaged", open Terminal and run:
       xattr -cr /Applications/PhoneSync.app
   then open it again.
3. Your browser opens PhoneSync automatically. Plug in your iPhone, unlock
   it, tap Trust — or open Wi-Fi Upload and scan the QR code with your
   iPhone camera (same Wi-Fi). If macOS asks about local network access /
   incoming connections, click Allow (needed for Wi-Fi upload).

Your photos never leave your devices. No account, no cloud upload.
Settings: ~/Library/Application Support/PhoneSync
Website: https://getphonesync.pages.dev
