# Kosher Audio - handoff

Public site: https://kosher-audio.web.app  (Firebase Hosting site `kosher-audio` in project `map-for-rabbi-goldstein`, free Spark plan)
Helper API: https://kosher-audio-api.mg85.workers.dev  (Cloudflare Worker `kosher-audio-api`, free plan, KV namespace `kosher-audio-feedback`)
Code: https://github.com/mg85-code/kosher-audio

The old Kosher Audio downloader was retired (Dec 2026): its page, files and app are gone, `/downloader` redirects to the home page (firebase.json), and the Worker's link and audio endpoints return 410. Everything here is Jewdio.

## Deploy
- Never run tools/deploy_site.sh by hand for catalog changes; pushes to main deploy app changes automatically (.github/workflows/deploy.yml).
- Worker: `cd worker && wrangler deploy` (Cloudflare). Allowed web origins are in `worker/index.js` (ALLOWED_ORIGINS).

## Rules
Free tier only. No paid services. Never put message contents or sender details in public endpoints.

## Jewdio (site root) - Dec 16 sync
- The site root (https://kosher-audio.web.app/) is Jewdio, the podcast app.
- Source of truth for Jewdio is the repo root (index.html, sw.js, episodes.json, dl/jewdio.apk). tools/deploy_site.sh copies them into public/ and deploys.
- GitHub had fallen 40 versions behind the live site (v214 vs v254). Commit to GitHub before every deploy so this does not happen again.
- deploy_site.sh now also ships privacy.html and .well-known/assetlinks.json (needed so the Android app opens full screen).

## Full-archive search (Dec 2026)
- `tools/build_search.py` builds `search/` (word index + title blocks for every episode) from `episodes.json` + `archives/`.
- `.github/workflows/search-index.yml` runs it automatically after any push that changes the catalog, and commits `search/`. Nothing to do by hand.
- The app reads it from GitHub Pages (`https://mg85-code.github.io/kosher-audio/search/`) and shows a "From All Episodes" section in search.
