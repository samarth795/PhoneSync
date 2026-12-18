# Code signing & notarization (future)

Current release builds are **unsigned**. That is honest and workable for
early users, with first-open warnings documented in the install READMEs:

- Windows SmartScreen: "More info → Run anyway"
- macOS Gatekeeper: right-click → Open (once)

## To sign later

### Windows
1. Buy an OV/EV code-signing certificate (or Azure Trusted Signing).
2. In `release.yml`, after PyInstaller, sign `dist/PhoneSync/PhoneSync.exe`
   with `signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256`.
   Store the certificate as a GitHub Actions secret; never commit it.

### macOS
1. Enroll in the Apple Developer Program ($99/yr) for a Developer ID cert.
2. Sign with hardened runtime:
   `codesign --deep --force --options runtime --sign "Developer ID Application: …" dist/PhoneSync.app`
3. Notarize: `xcrun notarytool submit PhoneSync-macOS.dmg --apple-id … --team-id … --wait`,
   then `xcrun stapler staple PhoneSync-macOS.dmg`.
4. Store credentials as GitHub Actions secrets.

Until then, keep the unsigned warnings prominent in README + landing page.
