#!/bin/bash
# Sync the podcast app into public/ (Firebase Hosting root) and deploy.
# Downloader lives in public/downloader/, untouched here.
set -e
cd "$(dirname "$0")/.."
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
        all_ids=[e['id'] for e in show['episodes'] + archive]
        if len(set(all_ids)) != len(all_ids) or len(all_ids) != show['episode_count']:
            sys.exit(f"ABORT: archive mismatch for {show['id']}")
        count+=len(all_ids)
    totals=json.loads(Path('catalog-totals.json').read_text())
    if totals != {'episodes':count,'shows':n}:
        sys.exit('ABORT: catalog total mismatch')
PY
cp index.html sw.js manifest.webmanifest icon.svg og-card.jpg wordmark-dark.png wordmark-light.png privacy.html episodes.json public/
mkdir -p public/.well-known && cp .well-known/assetlinks.json public/.well-known/
for f in index.html sw.js episodes.json privacy.html .well-known/assetlinks.json dl/jewdio.apk; do [ -s "$f" ] || { echo "ABORT: $f is empty or missing"; exit 1; }; done
grep -q 'ka-shell-v' sw.js || { echo "ABORT: sw.js has no shell version"; exit 1; }
node --check sw.js || { echo "ABORT: sw.js invalid"; exit 1; }
rm -rf public/icons public/dl
cp -r icons dl public/
if [ -f catalog-totals.json ]; then cp catalog-totals.json public/; fi
# The archive shards live on GitHub Pages, not on this Firebase site.
GOOGLE_APPLICATION_CREDENTIALS=${GOOGLE_APPLICATION_CREDENTIALS:-/home/sandbox/.vault/firebase-service-account-key-5a6785/password} \
  ~/npm-global/bin/firebase deploy --only hosting:kosher-audio --project map-for-rabbi-goldstein
