# Enabling Windows/macOS installer builds

GitHub does not let Muse's app push workflow files, so add them once:

1. In the PhoneSync repo on GitHub: **Add file → Create new file**
2. Name it `.github/workflows/release.yml` and paste the contents of
   `packaging/workflows/release.yml` from this folder. Commit.
3. Repeat for `.github/workflows/ci.yml` with `packaging/workflows/ci.yml`.
4. Go to **Actions → Release builds → Run workflow** to build the
   Windows and macOS apps, or push a tag like `v1.0.0` to publish them
   on the Releases page.
