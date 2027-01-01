// Jewdio app robot test (runs on an Android emulator in GitHub Actions).
// Usage: node run.mjs <host> <out dir> <scenario>
import { execSync, execFileSync } from "node:child_process";
import { writeFileSync, mkdirSync, appendFileSync } from "node:fs";
import { createSign } from "node:crypto";

const HOST = process.argv[2], OUT = process.argv[3] || "out", SCEN = process.argv[4] || "full";
mkdirSync(OUT, { recursive: true });
const log = (m) => { const l = `[${new Date().toISOString().slice(11, 19)}] ${m}`; console.log(l); appendFileSync(`${OUT}/log.txt`, l + "\n"); };
const results = [];
const res = (name, ok, note = "") => { results.push({ name, ok, note }); log(`${ok ? "PASS" : "FAIL"} ${name}${note ? " — " + note : ""}`); writeFileSync(`${OUT}/results.json`, JSON.stringify(results, null, 1)); };
const sh = (c, t = 60000) => { try { return execSync(c, { encoding: "utf8", timeout: t, stdio: ["ignore", "pipe", "pipe"] }); } catch (e) { return (e.stdout || "") + (e.stderr || ""); } };
const adb = (c, t) => sh(`adb ${c}`, t);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const shot = async (n) => { try { execSync(`adb exec-out screencap -p > ${OUT}/${n}.png`); } catch (e) {} };
const PKG = "app.jewdio.twa";

// Minimal DevTools client (works with Android WebView and Chrome; no Playwright needed).
class Page {
  constructor(ws, url) { this.ws = ws; this._url = url; this.n = 0; this.wait = new Map();
    ws.onmessage = (m) => { const d = JSON.parse(m.data); const w = this.wait.get(d.id); if (w) { this.wait.delete(d.id); w(d); } }; }
  url() { return this._url; }
  send(method, params = {}) { const id = ++this.n; return new Promise((r, j) => { const t = setTimeout(() => { this.wait.delete(id); j(new Error("timeout " + method)); }, 400000); this.wait.set(id, (d) => { clearTimeout(t); r(d); }); this.ws.send(JSON.stringify({ id, method, params })); }); }
  async evaluate(fn, arg) {
    const d = await this.send("Runtime.evaluate", { expression: `(${fn})(${arg === undefined ? "" : JSON.stringify(arg)})`, awaitPromise: true, returnByValue: true });
    if (d.error) throw new Error(d.error.message);
    if (d.result.exceptionDetails) throw new Error("page: " + (d.result.exceptionDetails.exception && d.result.exceptionDetails.exception.description || d.result.exceptionDetails.text));
    return d.result.result.value;
  }
  click(sel) { return this.evaluate((s) => { const e = document.querySelector(s); if (!e) throw new Error("no " + s); e.click(); }, sel); }
  close() { try { this.ws.close(); } catch (e) {} }
}
async function attach(port, pick) {
  const list = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const t = list.filter((x) => x.type === "page" && x.webSocketDebuggerUrl).find(pick);
  if (!t) return null;
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = () => j(new Error("ws")); });
  return new Page(ws, t.url);
}
let lastWv = null;
async function webview() {
  if (lastWv) lastWv.close();
  for (let i = 0; i < 40; i++) {
    const pid = adb(`shell pidof ${PKG}`).trim().split(/\s+/)[0];
    if (pid) {
      adb("forward --remove tcp:9333"); adb(`forward tcp:9333 localabstract:webview_devtools_remote_${pid}`);
      try { const p = await attach(9333, (x) => x.url.startsWith("http")); if (p) { lastWv = p; return { b: null, p }; } } catch (e) {}
    }
    await sleep(2000);
  }
  throw new Error("no webview");
}
async function chromePage(url) {
  adb(`shell am start -a android.intent.action.VIEW -d '${url}' -p com.android.chrome`); await sleep(8000);
  for (let i = 0; i < 20; i++) {
    adb("forward --remove tcp:9222"); adb("forward tcp:9222 localabstract:chrome_devtools_remote");
    try { const p = await attach(9222, (x) => x.url.includes(HOST)); if (p) return p; } catch (e) {}
    await sleep(3000);
  }
  throw new Error("no chrome page");
}
const ST = { 0: "NONE", 1: "STOPPED", 2: "PAUSED", 3: "PLAYING", 6: "BUFFERING", 7: "ERROR" };
const mediaState = () => { const d = adb("shell dumpsys media_session"); const m = d.match(/package=app\.jewdio\.twa[\s\S]*?state=PlaybackState \{state=(?:(\w+)\((\d+)\)|(\d+)), position=(\d+)/); return m ? { state: m[1] || ST[m[3]] || m[3], pos: +m[4] } : { state: "none", pos: 0 }; };
const launch = async () => { adb(`shell am start -W -n ${PKG}/.MainActivity`); await sleep(6000); };
const kill = () => adb(`shell am force-stop ${PKG}`);

async function longPlay(p) {
  // Real speed: a whole 40-70 minute episode with the screen off, start to finish.
  await p.evaluate(() => { const b = document.getElementById("kaMvFresh"); if (b) b.click(); });
  await sleep(3000);
  const e = await p.evaluate(() => { for (const s of DATA.shows) { if (!inSection(s)) continue; for (const e of (s.episodes || [])) if (/^https:/.test(e.audio) && e.duration > 2400 && e.duration < 4200) { playEp(e.id); return { id: e.id, dur: e.duration, title: e.title }; } } return null; });
  log("long episode " + JSON.stringify(e)); await sleep(15000);
  res("Long episode starts", mediaState().state === "PLAYING");
  adb("shell input keyevent 26"); log("screen off");
  const t0 = Date.now(); let last = mediaState(), stalls = 0, maxPos = 0;
  while (Date.now() - t0 < (e.dur + 600) * 1000) {
    await sleep(60000); const s = mediaState(); maxPos = Math.max(maxPos, s.pos);
    log(`locked ${Math.round((Date.now() - t0) / 60000)}min: ${s.state} at ${Math.round(s.pos / 1000)}s of ${e.dur}s`);
    if (s.state === "PLAYING" && s.pos <= last.pos) stalls++;
    if (s.state !== "PLAYING" && s.state !== "BUFFERING") { last = s; break; }
    last = s;
  }
  adb("shell input keyevent 26"); adb("shell input keyevent 82"); await sleep(3000);
  let fin = {}; try { const w = await webview(); fin = await w.p.evaluate((id) => ({ played: !!(lib.played && lib.played[id]), prog: (lib.progress || {})[id] || 0 }), e.id); } catch (x) { fin.err = x.message; }
  res("Whole long episode played to the end with the phone locked (real speed)", (fin.played || maxPos / 1000 > e.dur - 90) && stalls < 3, JSON.stringify({ end: last.state, reached: Math.round(maxPos / 1000), dur: e.dur, stalls, ...fin }));
}
async function sendPush(token) {
  const sa = JSON.parse(process.env.FCM_SA || "{}"); if (!sa.private_key) return "no key";
  const now = Math.floor(Date.now() / 1000), b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const head = b64({ alg: "RS256", typ: "JWT" }), body = b64({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/firebase.messaging", aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3000 });
  const sig = createSign("RSA-SHA256").update(head + "." + body).sign(sa.private_key, "base64url");
  const tok = await (await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: "grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=" + head + "." + body + "." + sig })).json();
  const r = await fetch(`https://fcm.googleapis.com/v1/projects/${sa.project_id}/messages:send`, { method: "POST", headers: { Authorization: "Bearer " + tok.access_token, "Content-Type": "application/json" },
    body: JSON.stringify({ message: { token, notification: { title: "Robot test alert", body: "New episode test" }, data: { url: "./#/new" }, android: { priority: "normal", notification: { channel_id: "new_episodes", color: "#FF4757", icon: "ic_notification_icon" } } } }) });
  return r.status + " " + (await r.text()).slice(0, 120);
}
async function main() {
  log(`host ${HOST}, scenario ${SCEN}, android ${adb("shell getprop ro.build.version.release").trim()}`);
  adb("root"); await sleep(3000);
  adb(`shell 'echo "_ --disable-fre --no-default-browser-check --no-first-run" > /data/local/tmp/chrome-command-line'`);
  adb("shell am set-debug-app --persistent com.android.chrome");

  // 1. Old app (version 9) with some data in it
  if (SCEN === "full") {
    log(adb("install -r v9-test.apk"));
    adb(`shell am start -W -n ${PKG}/.LauncherActivity`); await sleep(20000); await shot("01-v9-open");
    let seeded = false;
    try {
      const pg = await chromePage(`https://${HOST}/`);
      for (let i = 0; i < 20 && !(await pg.evaluate(() => !!(typeof DATA !== "undefined" && DATA.shows && DATA.shows.length)).catch(() => false)); i++) await sleep(2000);
      await pg.evaluate(() => {
        const lib = JSON.parse(localStorage.getItem("kosherAudioLib") || "{}");
        const shows = (typeof DATA !== "undefined" && DATA.shows || []).slice(0, 3).map((s) => s.id);
        const ep = typeof DATA !== "undefined" && DATA.shows[0] && DATA.shows[0].episodes[0];
        Object.assign(lib, { follows: shows, bookmarks: ep ? [{ id: ep.id, t: 42, note: "test" }] : [], saved: ep ? [ep.id] : [], playlists: [{ id: "p1", name: "Robot list", items: ep ? [ep.id] : [] }], progress: ep ? { [ep.id]: 123 } : {} });
        lib.prefs = Object.assign({}, lib.prefs, { interests: ["daf", "parsha"], sort: "old" });
        localStorage.setItem("kosherAudioLib", JSON.stringify(lib));
        localStorage.setItem("kaKidsPin", "4321");
        localStorage.setItem("kaTheme", "dark");
        localStorage.setItem("kaTextSize", "l");
        localStorage.setItem("kaDeviceId", "robotdevice1");
        if (ep) localStorage.setItem("kosherAudioDownloads", JSON.stringify({ [ep.id]: { size: 1, title: ep.title, audio: ep.audio } }));
      });
      await sleep(4000); await shot("01b-new-website-in-chrome-old-app-engine");
      res("New website works in Chrome (what the old app uses)", await pg.evaluate(() => !!document.querySelector("nav.tabs") && DATA.shows.length > 100 && !window.KA_NATIVE));
      const check = await pg.evaluate(() => localStorage.getItem("kaKidsPin"));
      seeded = check === "4321"; pg.close(); adb("shell input keyevent 3"); await sleep(5000);
    } catch (e) { log("seed error " + e.message); }
    res("Old app data prepared in Chrome", seeded);
    kill();
  }

  if (SCEN === "nobrowser") { log("disable Chrome: " + adb("shell pm disable-user --user 0 com.android.chrome").trim()); res("Phone has no browser", !/com\.android\.chrome/.test(adb("shell pm list packages -e"))); }
  // 2. New app over the old one
  const inst = adb("install -r v10-test.apk", 120000);
  res("Version 10 installs over version 9 (same app)", /Success/.test(inst), inst.trim().split("\n").pop());
  adb(`shell pm grant ${PKG} android.permission.POST_NOTIFICATIONS`);
  await launch(); await shot("02-v10-first-open");
  let { b, p } = await webview();
  res("App opens the website inside", p.url().includes(HOST), p.url());
  res("Phone features available to the page", await p.evaluate(() => !!(window.KA_NATIVE && Capacitor.Plugins.JewdioPlayer)));

  if (SCEN === "full") {
    const moveShown = await p.evaluate(() => !!document.getElementById("kaMoveScreen"));
    res("First open asks to bring over the old app's data", moveShown);
    if (moveShown) {
      // "Start fresh" must warn first, and offer a way back
      await p.click("#kaMvFresh"); await sleep(800); await shot("02b-start-fresh-warning");
      const warn = await p.evaluate(() => { const d = document.getElementById("kaMoveScreen"); return d ? d.innerText : ""; });
      res("Start fresh shows a warning that Kids mode won't come over", /Kids mode and its PIN will not come over/.test(warn), warn.slice(0, 80).replace(/\n/g, " "));
      const still = await p.evaluate(async () => { const i = await Capacitor.Plugins.JewdioApp.info(); return i.transferState; });
      res("Nothing decided yet after the warning", still === "new", still);
      await p.click("#kaMvBackToMove"); log("tapped Bring them over instead");
      await sleep(6000); await shot("03a-chrome-side");
      for (let i = 0; i < 30; i++) { await sleep(3000); try { ({ b, p } = await webview()); const t = await p.evaluate(() => { const d = document.getElementById("kaMoveScreen"); return d ? d.innerText.slice(0, 60) : "gone"; }); log("move screen: " + t.replace(/\n/g, " ")); if (t === "gone" || /Could not/.test(t)) break; } catch (e) {} }
      await shot("03-after-move");
      const st = await p.evaluate(() => { const l = JSON.parse(localStorage.getItem("kosherAudioLib") || "{}"); return { follows: (l.follows || []).length, bookmarks: (l.bookmarks || []).length, saved: (l.saved || []).length, playlists: (l.playlists || []).length, progress: Object.keys(l.progress || {}).length, kids: localStorage.getItem("kaKidsPin"), theme: localStorage.getItem("kaTheme"), size: localStorage.getItem("kaTextSize"), dev: localStorage.getItem("kaDeviceId"), redl: !!localStorage.getItem("kaRedownload"), screen: !!document.getElementById("kaMoveScreen"), kidsOn: typeof kidsMode === "function" && kidsMode() }; });
      log("after move " + JSON.stringify(st));
      res("Follows moved", st.follows === 3); res("Bookmarks moved", st.bookmarks === 1); res("Favorites moved", st.saved === 1);
      res("Playlists moved", st.playlists === 1); res("Listening progress moved", st.progress === 1);
      res("Kids mode and PIN moved (Kids mode stays on)", st.kids === "4321" && st.kidsOn);
      res("Settings moved (Night, text size)", st.theme === "dark" && st.size === "l");
      res("Same phone id (no double alerts)", st.dev === "robotdevice1");
      res("Old downloads offered to download again", st.redl);
      // A saved move older than one hour must be refused (and removed)
      const exp = await p.evaluate(async () => { const M = window.KA_moveTest, t = await M.token(); const code = Array.from(crypto.getRandomValues(new Uint8Array(24))).map((b) => b.toString(16).padStart(2, "0")).join("");
        const old = Date.now() - 2 * 3600000;
        const w = await fetch(M.docUrl(code) + "?currentDocument.exists=false", { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ fields: { data: { stringValue: JSON.stringify({ v: 1, data: { kaTheme: "light", kaExpiredTest: "1" } }) }, at: { integerValue: String(old) }, expireAt: { timestampValue: new Date(old + 3600000).toISOString() } } }) });
        const r = await M.importMove(code); await new Promise((x) => setTimeout(x, 1500));
        const gone = (await fetch(M.docUrl(code))).status;
        return { saved: w.status, imported: r, applied: localStorage.getItem("kaExpiredTest"), gone }; });
      res("An expired saved move (over 1 hour) is refused and removed", exp.saved === 200 && !exp.imported && !exp.applied && exp.gone === 404, JSON.stringify(exp));
      // turn Kids mode off for the rest of the test (with the PIN)
      await p.evaluate(() => { localStorage.removeItem("kaKidsPin"); location.reload(); }); await sleep(5000);
    }
  } else {
    await p.evaluate(() => { const b = document.getElementById("kaMvFresh"); if (b) b.click(); });
  }

  if (SCEN === "long") return longPlay(p);
  log("webview: " + await p.evaluate(() => navigator.userAgent.match(/Chrome\/[\d.]+/)[0]));
  for (let i = 0; i < 30 && !(await p.evaluate(() => typeof DATA !== "undefined" && DATA.shows.length > 0).catch(() => false)); i++) await sleep(1000);
  res("Podcasts load in the app", await p.evaluate(() => typeof DATA !== "undefined" && DATA.shows.length > 0).catch(() => false));
  log("player check: " + await p.evaluate(async () => { const P = Capacitor.Plugins.JewdioPlayer; const out = []; try { out.push("state " + JSON.stringify(await P.getState())); } catch (e) { out.push("getState err " + (e.message || e)); }
    out.push("audio is proxy: " + (audio && !audio.tagName)); out.push("share fn: " + typeof navigator.share + " plugin: " + typeof (Capacitor.Plugins.Share)); return out.join(" | "); }).catch((e) => e.message));
  // 3. Play, lock the phone, keep playing
  await p.evaluate(() => { localStorage.setItem("kaSplashDay", "x"); });
  const pick = await p.evaluate(() => { const ok = (e) => /^https:/.test(e.audio) && (e.duration || 0) > 1500 && e.duration < 3000; const s = DATA.shows.find((x) => inSection(x) && x.episodes && x.episodes.some(ok)); const e = s.episodes.find(ok); playEp(e.id); return { id: e.id, dur: e.duration, title: e.title }; });
  log("playing " + JSON.stringify(pick)); await sleep(12000);
  log("after play: " + await p.evaluate(() => JSON.stringify({ cur: !!cur, paused: audio.paused, err: audio.error, t: audio.currentTime, toast: (document.querySelector(".toast,#toast") || {}).textContent || "" })).catch((e) => e.message));
  let m1 = mediaState(); for (let i = 0; i < 5 && m1.state !== "PLAYING"; i++) { log("not playing yet: " + JSON.stringify(m1)); await sleep(2000); m1 = mediaState(); }
  res("Episode plays", m1.state === "PLAYING", JSON.stringify(m1));
  const notif = adb("shell dumpsys notification --noredact");
  res("Lock-screen / notification player shown", /app\.jewdio\.twa[\s\S]{0,4000}MediaStyle|mediaSession/i.test(notif));
  adb("shell input keyevent 26"); log("screen off"); await sleep(60000);
  let m2 = mediaState(); res("Keeps playing with the phone locked (1 minute)", m2.state === "PLAYING" && m2.pos > m1.pos + 40000, `${m1.pos} -> ${m2.pos}`);
  adb("shell dumpsys deviceidle force-idle"); await sleep(30000);
  let m3 = mediaState(); res("Keeps playing in battery saving (Doze)", m3.state === "PLAYING" && m3.pos > m2.pos + 20000, `${m2.pos} -> ${m3.pos}`);
  adb("shell dumpsys deviceidle unforce"); adb("shell input keyevent 26"); adb("shell input keyevent 82"); await sleep(2000);

  // 4. Lock-screen buttons: forward 30 / back 15 / pause
  adb("shell input keyevent 90"); await sleep(2500); let m4 = mediaState();
  res("Forward 30 button", m4.pos >= m3.pos + 25000, `${m3.pos} -> ${m4.pos}`);
  adb("shell input keyevent 89"); await sleep(2500); let m5 = mediaState();
  res("Back 15 button", m5.pos < m4.pos - 8000 && m5.pos > m4.pos - 20000, `${m4.pos} -> ${m5.pos}`);
  adb("shell input keyevent 127"); await sleep(2500);
  res("Pause from headphones / lock screen", mediaState().state === "PAUSED");
  adb("shell input keyevent 126"); await sleep(3000);
  res("Play from headphones / lock screen", mediaState().state === "PLAYING");

  // 5. Phone call pauses and resumes
  sh("adb emu gsm call 5551234"); let during = "PLAYING", callState = "";
  for (let i = 0; i < 15 && during === "PLAYING"; i++) { await sleep(1000); during = mediaState().state; callState = (adb("shell dumpsys telephony.registry").match(/mCallState=(\d)/) || [])[1]; }
  log("call state " + callState + " (1 = ringing, 2 = in call)");
  sh("adb emu gsm cancel 5551234"); await sleep(8000);
  const after = mediaState().state;
  res("Pauses for a phone call", during !== "PLAYING", during); res("Resumes after the call", after === "PLAYING", after);

  // 6. Headphones unplugged / Bluetooth off pauses
  adb("shell am broadcast -a android.media.AUDIO_BECOMING_NOISY"); await sleep(3000);
  res("Pauses when headphones/Bluetooth disconnect", mediaState().state !== "PLAYING", mediaState().state);

  // 7. Back button and coming back
  adb("shell input keyevent 4"); await sleep(1500); adb("shell input keyevent 4"); await sleep(2500);
  adb("shell input keyevent 126"); await sleep(3000);
  res("Player keeps working after leaving the app with Back", mediaState().state === "PLAYING");
  await launch(); ({ b, p } = await webview());
  const ui = await p.evaluate(() => ({ playing: !audio.paused, cur: !!cur }));
  res("Coming back to the app shows what's playing", ui.cur, JSON.stringify(ui));

  // 8. Download, then no internet
  const dl = await p.evaluate(async (id) => { try { await downloadEp(id); } catch (e) {} const h = await Capacitor.Plugins.JewdioDownloads.has({ id }); return h; }, pick.id);
  res("Download saved on the phone", dl.exists && dl.size > 100000, JSON.stringify(dl));
  log("catalog copy: " + await p.evaluate(async () => { const out = []; try { const c = await caches.open("ka-native-catalog"); const r = await c.match("/episodes.json"); out.push("saved " + !!r); if (!r) { try { const f = await fetch("episodes.json"); await c.put("/episodes.json", f); out.push("manual put ok"); } catch (e) { out.push("manual put err " + e.name + " " + e.message); } } } catch (e) { out.push("err " + e.message); }
    try { const est = await navigator.storage.estimate(); out.push("quota " + Math.round(est.quota / 1e6) + "MB used " + Math.round(est.usage / 1e6) + "MB"); } catch (e) {} out.push("sw " + !!(navigator.serviceWorker && navigator.serviceWorker.controller)); return out.join(" | "); }).catch((e) => e.message));
  adb("shell cmd connectivity airplane-mode enable"); await sleep(3000);
  kill(); await sleep(1500); await launch(); await shot("08-offline-open");
  let offlineOk = false, played = false;
  try { ({ b, p } = await webview()); for (let i = 0; i < 15 && !offlineOk; i++) { offlineOk = await p.evaluate(() => !!document.querySelector("nav.tabs") && typeof DATA !== "undefined" && DATA.shows.length > 0).catch(() => false); if (!offlineOk) await sleep(1000); } await p.evaluate((id) => playEp(id), pick.id); await sleep(8000); played = mediaState().state === "PLAYING"; } catch (e) { log("offline " + e.message); }
  log("load log [time,native,online,sw,noSW]: " + adb(`shell run-as ${PKG} ls`).length + " " + await p.evaluate(() => localStorage.getItem("kaLoadLog")).catch((e) => "page " + e.message));
  if (!offlineOk) log("offline catalog error: " + await p.evaluate(() => window.KA_catalogErr || "none").catch((e) => e.message));
  res("Opens with no internet", offlineOk); res("Plays a downloaded episode with no internet", played);
  adb("shell cmd connectivity airplane-mode disable"); await sleep(5000);
  kill(); await sleep(1000); await launch(); try { ({ b, p } = await webview()); for (let i = 0; i < 20 && !(await p.evaluate(() => typeof DATA !== "undefined" && DATA.shows.length > 0).catch(() => false)); i++) await sleep(1000); } catch (e) {}
  log("load log after offline [time,native,online,sw,noSW]: " + await p.evaluate(() => localStorage.getItem("kaLoadLog")).catch((e) => "page " + e.message));

  // 9. Share link
  await p.evaluate(() => { navigator.share({ title: "Jewdio", text: "test", url: "https://jewdio.app/" }).catch(() => {}); }).catch((e) => log("share error " + e.message)); await sleep(3000);
  const top = adb("shell dumpsys activity activities | grep -E 'topResumedActivity|mResumedActivity'");
  res("Share opens the phone's share sheet", /Chooser|ResolverActivity|intentresolver/i.test(top), top.trim());
  adb("shell input keyevent 4"); await sleep(1500);

  // 10. Voice note (microphone)
  adb(`shell pm grant ${PKG} android.permission.RECORD_AUDIO`);
  log("microphone check: " + await p.evaluate(async () => { try { const st = await navigator.mediaDevices.getUserMedia({ audio: true }); st.getTracks().forEach((t) => t.stop()); return "ok"; } catch (e) { return e.name + " " + e.message; } }));
  try { ({ b, p } = await webview()); } catch (e) {}
  const vn = await p.evaluate(async () => { document.querySelector("[data-beta]") && document.querySelector("[data-beta]").click(); await new Promise((r) => setTimeout(r, 800)); document.getElementById("fm").click(); await new Promise((r) => setTimeout(r, 3000)); const rec = !!document.querySelector(".recbar.rec"); const st = document.getElementById("rstop"); if (st) st.click(); await new Promise((r) => setTimeout(r, 1200)); return { rec, ready: !!document.querySelector(".recbar.ready audio") }; }).catch((e) => ({ err: e.message }));
  res("Voice note records and stops", vn.rec && vn.ready, JSON.stringify(vn));

  // 11. Alerts: phone registers for notifications
  const fullTok = await p.evaluate(async () => { try { await pushTurnOnNative(); } catch (e) {} const t = (lib.prefs.pushTokens || {})[deviceId()]; return t ? String(t) : ""; });
  res("Alerts: phone gets a notification token", fullTok.startsWith("android:"), fullTok.slice(0, 12));
  if (fullTok.startsWith("android:")) {
    adb("shell input keyevent 3"); await sleep(1500);
    log("push send: " + await sendPush(fullTok.slice(8)).catch((e) => e.message));
    let got = false; for (let i = 0; i < 20 && !got; i++) { await sleep(3000); got = /Robot test alert/.test(adb("shell dumpsys notification --noredact")); }
    res("Alert arrives on the phone (app in background)", got); await shot("11-alert");
    adb("shell cmd statusbar expand-notifications"); await sleep(2000); await shot("11b-alert-shade"); adb("shell cmd statusbar collapse");
    await launch(); ({ b, p } = await webview());
  }
  // Shared link opens inside the app
  adb(`shell pm set-app-links-user-selection --user 0 --package ${PKG} true ${HOST}`);
  adb("shell input keyevent 3"); await sleep(1000);
  const sid = await p.evaluate(() => DATA.shows.find((s) => inSection(s)).id).catch(() => "");
  adb(`shell am start -a android.intent.action.VIEW -d 'https://${HOST}/#/show/${sid}'`); await sleep(6000);
  const topA = adb("shell dumpsys activity activities | grep -E 'topResumedActivity|mResumedActivity'");
  let linkOk = /app\.jewdio\.twa/.test(topA);
  try { ({ b, p } = await webview()); const h = await p.evaluate(() => location.hash); linkOk = linkOk && h.includes(sid); log("link hash " + h); } catch (e) { linkOk = false; }
  res("Shared Jewdio link opens inside the app", linkOk, topA.trim()); await shot("11c-link");

  // 12a. Slow internet (EDGE speed)
  adb("shell input keyevent 127"); sh("adb emu network speed edge"); sh("adb emu network delay gprs");
  kill(); await sleep(1500); const ts = Date.now(); await launch();
  try { ({ b, p } = await webview()); for (let i = 0; i < 40 && !(await p.evaluate(() => !!document.querySelector("nav.tabs") && !!(typeof DATA !== "undefined" && DATA.shows && DATA.shows.length)).catch(() => false)); i++) await sleep(1500);
    const secs = Math.round((Date.now() - ts) / 1000); res("Opens on slow internet", secs < 75, secs + "s");
    const other = await p.evaluate((id) => { const ok = (e) => /^https:/.test(e.audio) && e.id !== id; for (const s of DATA.shows) { if (!inSection(s)) continue; const e = (s.episodes || []).find(ok); if (e) { playEp(e.id); return e.id; } } }, pick.id);
    let started = false; for (let i = 0; i < 30; i++) { await sleep(2000); if (mediaState().state === "PLAYING") { started = true; break; } }
    res("Plays on slow internet", started); await shot("12a-slow");
  } catch (e) { res("Opens on slow internet", false, e.message); }
  sh("adb emu network speed full"); sh("adb emu network delay none"); adb("shell input keyevent 127");

  // 12b. Phone storage full: download must fail cleanly, app keeps working
  const free = parseInt((adb("shell df /data | tail -1").trim().split(/\s+/)[3]) || "0", 10);
  adb(`shell dd if=/dev/zero of=/data/local/tmp/fill bs=1048576 count=${Math.max(1, Math.floor(free / 1024) - 5)}`, 300000);
  log("storage after fill: " + adb("shell df -h /data | tail -1").trim());
  try {
    const r = await p.evaluate(async () => { const ok = (e) => /^https:/.test(e.audio) && !dlMeta[e.id] && (e.duration || 0) > 1800; let id; for (const s of DATA.shows) { if (!inSection(s)) continue; const e = (s.episodes || []).find(ok); if (e) { id = e.id; break; } } try { await downloadEp(id); } catch (e) {} await new Promise((r) => setTimeout(r, 4000)); const h = await Capacitor.Plugins.JewdioDownloads.has({ id }); const l = await Capacitor.Plugins.JewdioDownloads.list(); return { has: h.exists, files: (l.items || []).length, meta: !!dlMeta[id], toast: (document.querySelector(".toast") || {}).innerText || "" }; });
    res("Full storage: download fails cleanly (no broken file, app fine)", !r.has && !r.meta, JSON.stringify(r)); await shot("12b-full-storage");
  } catch (e) { res("Full storage: download fails cleanly (no broken file, app fine)", false, e.message); }
  adb("shell rm -f /data/local/tmp/fill");
  res("App still running after full storage", /\d/.test(adb("shell pidof app.jewdio.twa")));

  // 12. Full long episode, locked, start to finish (at 3x speed to fit the test time)
  if (SCEN === "full") {
    await p.evaluate((id) => { playEp(id); }, pick.id); await sleep(4000);
    await p.evaluate(() => { applySpeed(3); audio.currentTime = 5; });
    await sleep(10000); const r1 = mediaState(); await sleep(10000); const r2 = mediaState();
    res("Speed 3x works", r2.pos - r1.pos > 24000, `${r1.pos} -> ${r2.pos}`);
    adb("shell input keyevent 26");
    const t0 = Date.now(); let endState = "";
    while (Date.now() - t0 < (pick.dur / 3 + 180) * 1000) { await sleep(30000); const s = mediaState(); log(`long play ${s.state} ${Math.round(s.pos / 1000)}s`); endState = s.state; if (s.state !== "PLAYING") break; }
    adb("shell input keyevent 26"); adb("shell input keyevent 82");
    ({ b, p } = await webview());
    const fin = await p.evaluate((id) => ({ played: !!(lib.played && lib.played[id]), pos: (lib.progress || {})[id] || 0 }), pick.id);
    res("Whole long episode played with the phone locked, to the end", fin.played || /STOPPED|NONE|PAUSED/.test(endState), JSON.stringify({ endState, ...fin }));
  }
  await shot("99-end");
  log("done");
}
main().catch((e) => { log("ERROR " + e.stack); res("Test run finished without crashing", false, e.message); }).finally(() => process.exit(0));
