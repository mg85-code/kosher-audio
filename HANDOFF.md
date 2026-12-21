# Kosher Audio - handoff

Public site: https://kosher-audio.web.app  (Firebase Hosting site `kosher-audio` in project `map-for-rabbi-goldstein`, free Spark plan)
Helper API: https://kosher-audio-api.mg85.workers.dev  (Cloudflare Worker `kosher-audio-api`, free plan, KV namespace `kosher-audio-feedback`)
Code: https://github.com/mg85-code/kosher-audio

Paste a podcast / Spotify podcast episode / Apple Podcasts / RSS / direct audio link. Get MP3 (standard 128k, high 192k) or M4A (AAC 128k), or the original file.
Songs from music services (Spotify tracks, Apple Music) are DRM locked and refused with a plain message. YouTube and SoundCloud are refused (need a paid server, and terms).

## Stack
- `public/index.html`: whole front end (no build). Hash route `#/owner` = private owner view (email and password sign in, mendelgoldstein85@gmail.com only).
- `public/vendor/`: ffmpeg.wasm 0.12 (single thread, same origin) for in-browser conversion. Convert limit 110 MB; bigger files use "original file".
- `public/sw.js`, `manifest.webmanifest`, icons: installable PWA.
- `worker/index.js`: resolves links (Spotify page meta -> show's public feed via Apple iTunes search -> episode enclosure), streams audio with CORS (`/api/file`), stores feedback in KV, counts, owner endpoints. When iTunes rate limits the Worker IP, the Worker returns `needlookup`/`needapple` and the browser does the iTunes lookup itself.
- Styles: `data-style` a (ivory/gold, default), b (navy), c (olive); `?pick` shows a picker, `?style=b&mode=dark` forces one. Day/night toggle saved on device.

## Deploy
- Site: `GOOGLE_APPLICATION_CREDENTIALS=<service account json> firebase deploy --only hosting:kosher-audio --project map-for-rabbi-goldstein`
- Worker: `cd worker && CLOUDFLARE_API_TOKEN=... CLOUDFLARE_ACCOUNT_ID=... wrangler deploy`
- Allowed web origins are in `worker/index.js` (ALLOWED_ORIGINS).

## Owner / counts
- Private: `GET/DELETE /api/admin/feedback` needs a Firebase ID token (email+password sign in, project map-for-rabbi-goldstein) for mendelgoldstein85@gmail.com, uid pinned in worker/index.js. Same account as the Rebbe's Waze login; "Set or reset password" on the owner page sends the reset email.
- Public counts only: `GET /api/count` -> `{"feedbackCount":N,"responses":N}` (My Apps launcher badge). Never returns contents.
- Feedback can include a voice note (data URL, ~2.5 MB max). No names, emails or phone numbers are collected.
- Stats (visits, downloads, shares): `POST /api/stat`, shown in the owner view.

## Rules
Free tier only. No paid services. Never put message contents or sender details in public endpoints.

## v3 polish (Dec 6)
- Step hint on empty home, close buttons and Esc on sheets, Back on owner view, "All episodes" back link from a show, auto-run on paste, Android-only "Get the Android app" pill (hidden in the app), centered sheets on desktop.
- Spotify show links (open.spotify.com/show/...) now list the show's episodes (Worker finds the feed; browser does the Apple lookup if the Worker is rate limited).
- NOTE: this repo root also holds a separate podcast-platform project (index.html, catalog.json, tools/). The downloader site is only `public/` and `worker/`.

## Jewdio (site root) - Dec 16 sync
- The site root (https://kosher-audio.web.app/) is Jewdio, the podcast app. The downloader lives at /downloader/.
- Source of truth for Jewdio is the repo root (index.html, sw.js, episodes.json, dl/jewdio.apk). tools/deploy_site.sh copies them into public/ and deploys.
- GitHub had fallen 40 versions behind the live site (v214 vs v254). Commit to GitHub before every deploy so this does not happen again.
- deploy_site.sh now also ships privacy.html and .well-known/assetlinks.json (needed so the Android app opens full screen).

## Full-archive search (Dec 2026)
- `tools/build_search.py` builds `search/` (word index + title blocks for every episode) from `episodes.json` + `archives/`.
- `.github/workflows/search-index.yml` runs it automatically after any push that changes the catalog, and commits `search/`. Nothing to do by hand.
- The app reads it from GitHub Pages (`https://mg85-code.github.io/kosher-audio/search/`) and shows a "From All Episodes" section in search.
