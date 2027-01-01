#!/bin/bash
# Sync the podcast app into public/ (Firebase Hosting root) and deploy.
# The old downloader page was removed; /downloader redirects to the home page (firebase.json).
set -e
cd "$(dirname "$0")/.."
# KEEP_LIVE_CATALOG=1 deploys app changes only: the catalog files are copied
# from the live site, so the published catalog stays exactly as it is.
if [ -n "$KEEP_LIVE_CATALOG" ]; then
  mkdir -p .live && curl -sf https://kosher-audio.web.app/episodes.json -o .live/episodes.json && curl -sf https://kosher-audio.web.app/catalog-totals.json -o .live/catalog-totals.json || { echo "ABORT: could not read the live catalog"; exit 1; }
  python3 -c "import json,sys; d=json.load(open('.live/episodes.json')); t=json.load(open('.live/catalog-totals.json')); n=len(d['shows']); print('live catalog', n, 'shows', t); sys.exit(0 if n>=1000 and t.get('shows')==n else 1)" || { echo "ABORT: live catalog looks wrong"; exit 1; }
else
python3 - <<'PY' || exit 1
import json,os,sys
from pathlib import Path
latest=json.load(open('episodes.json'))['shows']
n=len(latest)
try: o=len(json.load(open('public/episodes.json'))['shows'])
except Exception: o=0
if n<o and not os.environ.get('ALLOW_FEWER_SHOWS'):
    print(f"ABORT: episodes.json has {n} shows, live has {o}"); sys.exit(1)
if Path('catalog-totals.json').exists():
    count=0
    for show in latest:
        path=Path('archives')/(show['id']+'.json')
        archive=json.loads(path.read_text()) if path.exists() else []
        # The archive also holds the newest five (full text and pictures), so count distinct episodes.
        all_ids=set(e['id'] for e in show['episodes'] + archive)
        if len(all_ids) != show['episode_count']:
            sys.exit(f"ABORT: archive mismatch for {show['id']}")
        count+=len(all_ids)
    totals=json.loads(Path('catalog-totals.json').read_text())
    if totals != {'episodes':count,'shows':n}:
        sys.exit('ABORT: catalog total mismatch')
PY
fi
cp index.html sw.js manifest.webmanifest icon.svg og-card.jpg wordmark-dark.png wordmark-light.png privacy.html copyright.html terms.html episodes.json public/
mkdir -p public/.well-known && cp .well-known/assetlinks.json public/.well-known/
mkdir -p public/auth && cp auth/action.html public/auth/
for f in index.html sw.js episodes.json privacy.html .well-known/assetlinks.json dl/jewdio.apk; do [ -s "$f" ] || { echo "ABORT: $f is empty or missing"; exit 1; }; done
grep -q 'ka-shell-v' sw.js || { echo "ABORT: sw.js has no shell version"; exit 1; }
node --check sw.js || { echo "ABORT: sw.js invalid"; exit 1; }
rm -rf public/icons public/dl
cp -r icons dl public/
if [ -f catalog-totals.json ]; then cp catalog-totals.json public/; fi
if [ -n "$KEEP_LIVE_CATALOG" ]; then cp .live/episodes.json .live/catalog-totals.json public/; rm -rf .live; fi
# The archive shards live on GitHub Pages, not on this Firebase site.
GOOGLE_APPLICATION_CREDENTIALS=${GOOGLE_APPLICATION_CREDENTIALS:-/home/sandbox/.vault/firebase-service-account-key-5a6785/password} \
  "${FIREBASE_BIN:-$HOME/npm-global/bin/firebase}" deploy --only hosting:kosher-audio --project map-for-rabbi-goldstein --non-interactive
