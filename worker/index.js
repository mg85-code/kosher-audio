// Kosher Audio helper (Cloudflare Worker, free tier). Resolves links to public audio files,
// streams them with CORS, and stores feedback. No keys, no paid services.
const ALLOWED_ORIGINS = ['https://kosher-audio.web.app', 'https://kosher-audio.firebaseapp.com', 'https://jewdio.app', 'https://www.jewdio.app', 'http://localhost:5000', 'http://localhost:8080'];
const UA = 'Mozilla/5.0 (compatible; KosherAudio/1.0)';

const cors = (req, extra = {}) => {
  const o = req.headers.get('origin') || '';
  const ok = ALLOWED_ORIGINS.includes(o) || /^https:\/\/kosher-audio--[a-z0-9-]+\.web\.app$/.test(o);
  return { 'access-control-allow-origin': ok ? o : ALLOWED_ORIGINS[0], 'access-control-allow-methods': 'GET,POST,DELETE,HEAD,OPTIONS', 'access-control-allow-headers': 'content-type,range,authorization', 'access-control-expose-headers': 'content-length,content-range,accept-ranges,content-type', vary: 'origin', ...extra };
};
const json = (req, data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...cors(req) } });

const norm = s => (s || '').toLowerCase().replace(/&amp;/g, '&').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const decode = s => (s || '').replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'").trim();
const AUDIO_EXT = /\.(mp3|m4a|aac|wav|ogg|oga|opus|flac)(\?|#|$)/i;

async function get(url, opts = {}) {
  return fetch(url, { redirect: 'follow', headers: { 'user-agent': UA, ...(opts.headers || {}) }, cf: { cacheTtl: 300 } });
}

function parseDuration(d) {
  if (!d) return 0;
  d = String(d).trim();
  if (/^\d+$/.test(d)) return +d;
  const p = d.split(':').map(Number);
  if (p.some(isNaN)) return 0;
  return p.reduce((a, n) => a * 60 + n, 0);
}

async function readFeed(feedUrl, max = 400) {
  const r = await get(feedUrl);
  if (!r.ok) throw new Error('feed ' + r.status);
  const text = (await r.text()).slice(0, 6_000_000);
  const showTitle = decode((text.match(/<channel>[\s\S]*?<title>([\s\S]*?)<\/title>/) || [])[1]);
  const showImg = (text.match(/<itunes:image[^>]*href="([^"]+)"/) || text.match(/<image>[\s\S]*?<url>([^<]+)<\/url>/) || [])[1] || '';
  const items = [];
  const re = /<item[\s>][\s\S]*?<\/item>/g;
  let m;
  while ((m = re.exec(text)) && items.length < max) {
    const it = m[0];
    const enc = it.match(/<enclosure[^>]*url=["']([^"']+)["']/i);
    if (!enc) continue;
    items.push({
      title: decode((it.match(/<title>([\s\S]*?)<\/title>/) || [])[1]),
      audio: decode(enc[1]),
      duration: parseDuration((it.match(/<itunes:duration>([\s\S]*?)<\/itunes:duration>/) || [])[1]),
      image: (it.match(/<itunes:image[^>]*href="([^"]+)"/) || [])[1] || showImg,
      date: decode((it.match(/<pubDate>([\s\S]*?)<\/pubDate>/) || [])[1]),
    });
  }
  return { showTitle, showImg, items };
}

function pickEpisode(items, title, dur) {
  const t = norm(title);
  let c = items.filter(i => norm(i.title) === t);
  if (!c.length) c = items.filter(i => { const n = norm(i.title); return n && (n.includes(t) || t.includes(n)) && Math.min(n.length, t.length) > 8; });
  if (!c.length) return null;
  if (dur && c.length > 1) c.sort((a, b) => Math.abs(a.duration - dur) - Math.abs(b.duration - dur));
  return c[0];
}

async function itj(u) {
  try { const r = await get(u); if (!r.ok) return null; return await r.json(); } catch (e) { return null; }
}
async function itunesFeeds(show) {
  const j = await itj('https://itunes.apple.com/search?media=podcast&limit=5&term=' + encodeURIComponent(show));
  if (!j) { itunesFeeds.limited = true; return []; }
  const exact = j.results.filter(x => norm(x.collectionName) === norm(show));
  return (exact.length ? exact : j.results).slice(0, 3).map(x => x.feedUrl).filter(Boolean);
}

async function resolveSpotify(u) {
  itunesFeeds.limited = false;
  const page = await get(u.href.replace('/intl-', '/'), { headers: { 'accept-language': 'en' } });
  const html = await page.text();
  const meta = p => decode((html.match(new RegExp('<meta (?:property|name)="' + p + '" content="([^"]*)"')) || [])[1]);
  const title = meta('og:title');
  const desc = meta('og:description');
  const image = meta('og:image');
  const dur = +meta('music:duration') || 0;
  const show = desc.split(' · ')[0].trim();
  if (!title) return { error: 'unreadable', message: 'Could not read that Spotify link.' };
  // 1. search the show's public feed
  if (show) {
    for (const feed of await itunesFeeds(show)) {
      try {
        const f = await readFeed(feed);
        const ep = pickEpisode(f.items, title, dur);
        if (ep) return { kind: 'episode', source: 'Spotify', title: ep.title || title, show: f.showTitle || show, image: image || ep.image, duration: ep.duration || dur, audio: ep.audio };
      } catch (e) {}
    }
  }
  // 2. search Apple's episode index by title
  const j = await itj('https://itunes.apple.com/search?media=podcast&entity=podcastEpisode&limit=10&term=' + encodeURIComponent(title));
  if (!j) return { kind: 'needlookup', title, show, image, duration: dur };
  const hit = j.results.find(x => x.episodeUrl && norm(x.trackName) === norm(title)) || null;
  if (hit) return { kind: 'episode', source: 'Spotify', title: hit.trackName, show: hit.collectionName, image: image || hit.artworkUrl600, duration: Math.round((hit.trackTimeMillis || 0) / 1000), audio: hit.episodeUrl };
  return { error: 'spotify-only', message: "This one isn't on a public podcast feed, so it can't be downloaded. It may be Spotify-only.", title, show };
}

async function resolveSpotifyShow(u) {
  const showMsg = { error: 'showlink', message: "Couldn't open this show. Open one episode in Spotify, tap Share, Copy link, and paste it here." };
  try {
    const page = await get(u.href, { headers: { 'accept-language': 'en' } });
    const html = await page.text();
    const t = decode(((html.match(/<meta (?:property|name)="og:title" content="([^"]*)"/) || [])[1]) || '');
    if (!t) return showMsg;
    itunesFeeds.limited = false;
    for (const feed of await itunesFeeds(t)) { try { const r = await resolveFeed(feed); if (r.kind) return r; } catch (e) {} }
    if (itunesFeeds.limited) return { kind: 'needshow', title: t };
  } catch (e) {}
  return showMsg;
}

async function resolveApple(u) {
  const id = (u.pathname.match(/id(\d+)/) || [])[1];
  const ep = u.searchParams.get('i');
  if (!id) return { error: 'unreadable', message: 'Could not read that Apple Podcasts link.' };
  if (u.hostname.startsWith('music.')) return lockedResp();
  const j = await itj('https://itunes.apple.com/lookup?entity=podcastEpisode&limit=200&id=' + id);
  if (!j) return { kind: 'needapple', id, ep };
  const show = j.results.find(x => x.wrapperType === 'track' && x.kind === 'podcast') || j.results[0] || {};
  if (ep) {
    const hit = j.results.find(x => String(x.trackId) === ep && x.episodeUrl);
    if (hit) return { kind: 'episode', source: 'Apple Podcasts', title: hit.trackName, show: hit.collectionName, image: hit.artworkUrl600, duration: Math.round((hit.trackTimeMillis || 0) / 1000), audio: hit.episodeUrl };
  }
  if (show.feedUrl) return resolveFeed(show.feedUrl);
  return { error: 'notfound', message: 'No public audio found for that link.' };
}

async function resolveFeed(feedUrl) {
  const f = await readFeed(feedUrl);
  if (!f.items.length) return { error: 'notfound', message: 'That feed has no audio episodes.' };
  return { kind: 'show', show: f.showTitle, image: f.showImg, episodes: f.items.slice(0, 150).map(i => ({ title: i.title, audio: i.audio, duration: i.duration, date: i.date, image: i.image })) };
}

const lockedResp = () => ({ error: 'locked', message: "Songs from Spotify and Apple Music are locked by the service, so they can't be downloaded here. Podcasts and direct audio links work." });
const unsupportedResp = name => ({ error: 'unsupported', message: name + " links can't be downloaded here. Podcasts and direct audio links work." });

async function resolve(raw) {
  let u;
  try { u = new URL(raw.trim()); } catch (e) { return { error: 'badlink', message: "That doesn't look like a link." }; }
  if (!/^https?:$/.test(u.protocol)) return { error: 'badlink', message: "That doesn't look like a link." };
  const h = u.hostname.replace(/^www\./, '');
  if (h === 'open.spotify.com' || h === 'spotify.link' || h === 'spotify.com') {
    const p = u.pathname.replace(/^\/intl-[a-z-]+/, '');
    if (/^\/(track|album|playlist|artist)\//.test(p)) return lockedResp();
    if (/^\/episode\//.test(p)) return resolveSpotify(new URL('https://open.spotify.com' + p));
    if (/^\/show\//.test(p)) return resolveSpotifyShow(new URL('https://open.spotify.com' + p));
    return { error: 'unreadable', message: 'Could not read that Spotify link.' };
  }
  if (h === 'podcasts.apple.com' || h === 'music.apple.com') return resolveApple(u);
  if (/(^|\.)(youtube\.com|youtu\.be)$/.test(h)) return unsupportedResp('YouTube');
  if (/(^|\.)(soundcloud\.com)$/.test(h)) return unsupportedResp('SoundCloud');
  if (/(^|\.)(tidal\.com|deezer\.com|pandora\.com|amazon\.com|music\.youtube\.com)$/.test(h)) return lockedResp();
  // direct audio?
  if (AUDIO_EXT.test(u.pathname)) return directInfo(u);
  // try head
  try {
    const r = await fetch(u.href, { method: 'HEAD', redirect: 'follow', headers: { 'user-agent': UA } });
    const ct = r.headers.get('content-type') || '';
    if (/^audio\//i.test(ct) || /ogg|octet-stream/.test(ct) && AUDIO_EXT.test(r.url)) return directInfo(u, r);
    if (/xml|rss|atom/i.test(ct)) return resolveFeed(u.href);
  } catch (e) {}
  // maybe an RSS feed served as html/text
  try { const f = await resolveFeed(u.href); if (f.kind) return f; } catch (e) {}
  return { error: 'notfound', message: "Couldn't find downloadable audio at that link." };
}

async function directInfo(u, head) {
  const name = decodeURIComponent(u.pathname.split('/').pop() || 'audio').replace(AUDIO_EXT, '').replace(/[-_]+/g, ' ').trim() || 'Audio';
  let size = 0;
  try { head = head || await fetch(u.href, { method: 'HEAD', redirect: 'follow', headers: { 'user-agent': UA } }); size = +head.headers.get('content-length') || 0; } catch (e) {}
  return { kind: 'episode', source: u.hostname.replace(/^www\./, ''), title: name, show: u.hostname.replace(/^www\./, ''), image: '', duration: 0, size, audio: u.href };
}

async function proxy(req, url) {
  const t = url.searchParams.get('u');
  let target;
  try { target = new URL(t); } catch (e) { return json(req, { error: 'bad url' }, 400); }
  if (!/^https?:$/.test(target.protocol) || /^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.)/.test(target.hostname)) return json(req, { error: 'blocked' }, 400);
  const headers = { 'user-agent': UA };
  if (req.headers.get('range')) headers.range = req.headers.get('range');
  const r = await fetch(target.href, { method: req.method === 'HEAD' ? 'HEAD' : 'GET', headers, redirect: 'follow' });
  const ct = r.headers.get('content-type') || '';
  if (!/^(audio\/|video\/mp4|video\/ogg|application\/(octet-stream|ogg)|binary\/octet-stream)/i.test(ct) && !AUDIO_EXT.test(r.url)) return json(req, { error: 'not audio' }, 415);
  const out = { 'content-type': /^audio\//i.test(ct) ? ct : 'audio/mpeg', 'cache-control': 'public, max-age=3600', ...cors(req) };
  for (const k of ['content-length', 'content-range', 'accept-ranges']) if (r.headers.get(k)) out[k] = r.headers.get(k);
  const name = (url.searchParams.get('name') || '').replace(/[^\p{L}\p{N} ._()-]+/gu, '').slice(0, 120);
  if (url.searchParams.get('dl') && name) {
    const ext = ((r.url.match(AUDIO_EXT) || [])[1] || (ct.includes('mp4') || ct.includes('m4a') ? 'm4a' : 'mp3')).toLowerCase();
    out['content-disposition'] = `attachment; filename*=UTF-8''${encodeURIComponent(name + '.' + ext)}`;
  }
  return new Response(r.body, { status: r.status, headers: out });
}

const OWNER_EMAIL = 'mendelgoldstein85@gmail.com';
const OWNER_UID = 'fWF24I0zj5YuNp12g1lL0lwg9Fh2';
const PROJECT = 'map-for-rabbi-goldstein';
let jwks = null, jwksAt = 0;
const b64 = x => Uint8Array.from(atob(x.replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
async function isOwner(req) {
  try {
    const tok = (req.headers.get('authorization') || '').replace(/^Bearer /, '');
    const [h, p, sig] = tok.split('.');
    const head = JSON.parse(new TextDecoder().decode(b64(h)));
    const pay = JSON.parse(new TextDecoder().decode(b64(p)));
    if (Date.now() - jwksAt > 3600_000 || !jwks) { jwks = (await (await fetch('https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com')).json()).keys; jwksAt = Date.now(); }
    const jwk = jwks.find(k => k.kid === head.kid);
    if (!jwk || head.alg !== 'RS256') return false;
    const key = await crypto.subtle.importKey('jwk', jwk, { name: 'RSASSA-PKCS1-v1_5', hash: 'SHA-256' }, false, ['verify']);
    const ok = await crypto.subtle.verify('RSASSA-PKCS1-v1_5', key, b64(sig), new TextEncoder().encode(h + '.' + p));
    const now = Date.now() / 1000;
    return ok && pay.aud === PROJECT && pay.iss === 'https://securetoken.google.com/' + PROJECT && pay.exp > now && pay.email === OWNER_EMAIL && pay.sub === OWNER_UID && pay.firebase && pay.firebase.sign_in_provider === 'password';
  } catch (e) { return false; }
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === 'OPTIONS') return new Response(null, { headers: cors(req) });
    try {
      // The downloader was retired: these no longer resolve links or pass audio through.
      if (url.pathname === '/api/resolve' || url.pathname === '/api/file') return json(req, { error: 'gone', message: 'This service has ended. Visit https://kosher-audio.web.app' }, 410);
      if (url.pathname === '/api/feedback' && req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        const text = String(b.text || '').slice(0, 2000).trim();
        const audio = typeof b.audio === 'string' && b.audio.startsWith('data:audio/') && b.audio.length < 2_500_000 ? b.audio : '';
        if (!text && !audio) return json(req, { error: 'empty' }, 400);
        const id = String(Date.now()) + '-' + Math.random().toString(36).slice(2, 7);
        await env.FEEDBACK.put('fb:' + id, JSON.stringify({ text, audio, name: String(b.name || '').slice(0, 80), at: new Date().toISOString(), seen: false }));
        const n = (+(await env.FEEDBACK.get('count:feedback')) || 0) + 1;
        await env.FEEDBACK.put('count:feedback', String(n));
        return json(req, { ok: true });
      }
      if (url.pathname === '/api/count') {
        const n = +(await env.FEEDBACK.get('count:feedback')) || 0;
        const cr = json(req, { feedbackCount: n, responses: n });
        cr.headers.set('access-control-allow-origin', '*');
        return cr;
      }
      if (url.pathname === '/api/admin/feedback') {
        if (!(await isOwner(req))) return json(req, { error: 'owner only' }, 401);
        if (req.method === 'DELETE') {
          const id = url.searchParams.get('id') || '';
          if (!/^[\w-]+$/.test(id)) return json(req, { error: 'bad id' }, 400);
          await env.FEEDBACK.delete('fb:' + id);
          const l2 = await env.FEEDBACK.list({ prefix: 'fb:', limit: 1000 });
          await env.FEEDBACK.put('count:feedback', String(l2.keys.length));
          return json(req, { ok: true });
        }
        const l = await env.FEEDBACK.list({ prefix: 'fb:', limit: 200 });
        const items = await Promise.all(l.keys.map(async k => ({ id: k.name.slice(3), ...JSON.parse(await env.FEEDBACK.get(k.name)) })));
        const st = JSON.parse((await env.FEEDBACK.get('stats')) || '{}');
        return json(req, { items: items.sort((a, b) => b.at.localeCompare(a.at)), stats: st });
      }
      if (url.pathname === '/api/stat' && req.method === 'POST') {
        const b = await req.json().catch(() => ({}));
        const k = ['visits', 'downloads', 'shares'].includes(b.k) ? b.k : null;
        if (k) { const st = JSON.parse((await env.FEEDBACK.get('stats')) || '{}'); st[k] = (st[k] || 0) + 1; await env.FEEDBACK.put('stats', JSON.stringify(st)); }
        return json(req, { ok: true });
      }
      if (url.pathname === '/api/ping') return json(req, { ok: true });
    } catch (e) { return json(req, { error: 'server', message: 'Something went wrong. Try again.' }, 500); }
    return json(req, { error: 'not found' }, 404);
  },
};
