#!/usr/bin/env python3
"""Inventory public RSS feeds and follow their declared older pages.

Use a new output directory for a new census. Nonempty records are kept on
rerun so a stopped scan can resume. Delete an empty record to retry it.
"""
import argparse, json, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import time
from build_episodes import UA, CATALOG, parse_feed

parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
catalog = json.loads(CATALOG.read_text())['shows']
work = args.output
work.mkdir(parents=True, exist_ok=True)
def crawl(show):
 dest=work/(show['id']+'.json')
 if dest.is_file(): return
 u=show['feed']; page=0; links=set(); combined={}; error=''; initial=0; h=''
 try:
  while u and page<100 and u not in links:
   links.add(u)
   for retry in range(2):
    try:
     with urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=25) as response:
      data=response.read(48_000_001); resolved=response.geturl();h=urllib.parse.urlsplit(resolved).hostname
     if len(data)>48_000_000: raise ValueError('feed exceeds 48 MB')
     eps=parse_feed(data,show,limit=None)['episodes'];break
    except Exception:
     if retry==1: raise
     time.sleep(1)
   if page==0: initial=len(eps)
   for ep in eps: combined.setdefault(ep['id'],ep)
   page+=1
   tree=ET.fromstring(data); ch=tree.find('channel'); nxt=next((x.get('href') for x in ch.findall('{http://www.w3.org/2005/Atom}link') if x.get('rel') in ('next','prev-archive') and x.get('href')),None)
   u=None
   if nxt:
    url=urllib.parse.urljoin(resolved,nxt); parts=urllib.parse.urlsplit(url); source=urllib.parse.urlsplit(resolved)
    if parts.scheme=='https' and (parts.netloc==source.netloc or (source.netloc=='feeds.feedburner.com' and parts.netloc=='feeds.soundcloud.com')): u=url
    else: error='cross-origin next link not followed'
  if u and not error: error='pagination loop or page limit'
 except Exception as e: error=type(e).__name__+': '+str(e)[:150]
 dates=[x['date'] for x in combined.values() if x['date']]
 rec={'id':show['id'],'host':h,'title':show['title'],'feed':show['feed'],'pages':page,'feed_first_page':initial,'oldest':min(dates,default=''),'newest':max(dates,default=''),'error':error,'episodes':list(combined.values())}
 temp=dest.with_suffix('.tmp'); temp.write_text(json.dumps(rec,ensure_ascii=False,separators=(',',':'))); temp.replace(dest)
 print(show['id'],len(combined),page,rec['oldest'],bool(error),flush=True)
with ThreadPoolExecutor(10) as ex: list(ex.map(crawl,catalog))
