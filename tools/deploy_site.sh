#!/bin/bash
# Sync the podcast app into public/ (Firebase Hosting root) and deploy.
# Downloader lives in public/downloader/, untouched here.
set -e
cd "$(dirname "$0")/.."
python3 - <<'PY' || exit 1
import json,os,sys
n=len(json.load(open('episodes.json'))['shows'])
try: o=len(json.load(open('public/episodes.json'))['shows'])
except Exception: o=0
if n<o and not os.environ.get('ALLOW_FEWER_SHOWS'):
    print(f"ABORT: episodes.json has {n} shows, live has {o}"); sys.exit(1)
PY
cp index.html sw.js manifest.webmanifest icon.svg og-card.jpg wordmark-dark.png wordmark-light.png episodes.json public/
for f in index.html sw.js episodes.json; do [ -s "$f" ] || { echo "ABORT: $f is empty or missing"; exit 1; }; done
grep -q 'ka-shell-v' sw.js || { echo "ABORT: sw.js has no shell version"; exit 1; }
node --check sw.js || { echo "ABORT: sw.js invalid"; exit 1; }
rm -rf public/icons public/dl
cp -r icons dl public/
GOOGLE_APPLICATION_CREDENTIALS=${GOOGLE_APPLICATION_CREDENTIALS:-/home/sandbox/.vault/firebase-service-account-key-5a6785/password} \
  ~/npm-global/bin/firebase deploy --only hosting:kosher-audio --project map-for-rabbi-goldstein
