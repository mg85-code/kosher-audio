// New-episode alerts for Jewdio (opt-in).
// Runs from .github/workflows/alerts.yml, Sunday to Thursday only.
// Reads who turned alerts on (prefs.pushTokens in kosherUsers, which only exists
// if the person signed in and tapped "Turn on alerts"), finds new episodes from
// the podcasts they follow in episodes.json, and sends at most one alert per
// person per day through Firebase Cloud Messaging (free).
// Never sends on Friday, Shabbos, Yom Tov or erev Yom Tov. Logs counts only:
// no names, emails or tokens.
import { readFileSync } from "node:fs";
import { initializeApp, applicationDefault } from "firebase-admin/app";
import { getFirestore } from "firebase-admin/firestore";
import { getMessaging } from "firebase-admin/messaging";

const DRY = process.env.DRY_RUN === "1";
const TZ = "America/New_York";

function ymd(d) {
  const p = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(d);
  const g = (t) => p.find((x) => x.type === t).value;
  return `${g("year")}-${g("month")}-${g("day")}`;
}
export function quietDay(d) {
  const wd = new Intl.DateTimeFormat("en-US", { timeZone: TZ, weekday: "short" }).format(d);
  if (wd === "Fri" || wd === "Sat") return true;
  const p = new Intl.DateTimeFormat("en-u-ca-hebrew", { timeZone: TZ, month: "long", day: "numeric" }).formatToParts(d);
  const m = (p.find((x) => x.type === "month") || {}).value || "";
  const n = +((p.find((x) => x.type === "day") || {}).value || 0);
  if (/^Elul/.test(m)) return n === 29;                                   // erev Rosh Hashana
  if (/^Tish/.test(m)) return [1, 2, 9, 10, 14, 15, 16, 21, 22, 23].includes(n);
  if (/^Nisan/.test(m)) return [14, 15, 16, 20, 21, 22].includes(n);
  if (/^Sivan/.test(m)) return [5, 6, 7].includes(n);
  return false;
}

async function main() {
  const now = new Date();
  if (quietDay(now) && process.env.FORCE !== "1") { console.log("Quiet day (Shabbos, Yom Tov or the day before): no alerts."); return; }
  const today = ymd(now);
  const yesterday = ymd(new Date(now.getTime() - 86400000));

  const catalog = JSON.parse(readFileSync("episodes.json", "utf8"));
  const shows = new Map(catalog.shows.map((s) => [s.id, s]));

  initializeApp({ credential: applicationDefault() });
  const db = getFirestore();
  const hiddenSnap = await db.collection("kosherHidden").get();
  const hidden = new Set(hiddenSnap.docs.map((d) => d.id));

  const users = await db.collection("kosherUsers").get();
  let people = 0, sent = 0, failed = 0, skipped = 0;
  for (const doc of users.docs) {
    let st = null;
    try { st = JSON.parse(doc.get("data") || "null"); } catch (e) {}
    const tokens = [...new Set(Object.values((st && st.prefs && st.prefs.pushTokens) || {}).filter((t) => typeof t === "string" && t.length > 20))];
    if (!tokens.length) continue;
    people++;
    const stateRef = db.collection("kosherAlertState").doc(doc.id);
    const state = (await stateRef.get()).data() || {};
    if (state.last === today) { skipped++; continue; }
    const since = state.last && state.last >= yesterday ? state.last : yesterday;
    const bad = new Set(state.bad || []);
    const live = tokens.filter((t) => !bad.has(t));
    if (!live.length) continue;

    const fresh = [];
    for (const id of (st.follows || [])) {
      const s = shows.get(id);
      if (!s || hidden.has(id.replace(/\//g, "_"))) continue;
      const eps = (s.episodes || []).filter((e) => e.date && e.date > since && e.date <= today && !hidden.has(String(e.id).replace(/\//g, "_")));
      if (eps.length) fresh.push({ s, eps });
    }
    if (!fresh.length) continue;

    const total = fresh.reduce((a, x) => a + x.eps.length, 0);
    let title, body, url;
    if (fresh.length === 1) {
      const { s, eps } = fresh[0];
      title = `New from ${s.title}`.slice(0, 80);
      body = eps.length === 1 ? eps[0].title : `${eps.length} new episodes`;
      url = `./#/show/${s.id}`;
    } else {
      title = `${total} new episodes`;
      const names = fresh.map((x) => x.s.title);
      body = "From " + names.slice(0, 3).join(", ") + (names.length > 3 ? ` and ${names.length - 3} more` : "");
      url = "./#/new";
    }
    if (DRY) { sent++; continue; }
    // Tokens from the Android app start with "android:" and get a normal Android notification.
    // Each phone has one token (saved under its device id), so nobody gets the same alert twice.
    const web = live.filter((t) => !t.startsWith("android:"));
    const app = live.filter((t) => t.startsWith("android:"));
    const record = (res, list) => res.responses.forEach((r, i) => {
      if (r.success) sent++;
      else {
        failed++;
        const code = (r.error && r.error.code) || "";
        if (/registration-token-not-registered|invalid-registration-token|invalid-argument/.test(code)) bad.add(list[i]);
      }
    });
    if (web.length) record(await getMessaging().sendEachForMulticast({
      tokens: web,
      data: { title, body: String(body).slice(0, 200), url },
      webpush: { headers: { Urgency: "normal", TTL: "43200" } },
    }), web);
    if (app.length) record(await getMessaging().sendEachForMulticast({
      tokens: app.map((t) => t.slice(8)),
      notification: { title, body: String(body).slice(0, 200) },
      data: { url },
      android: { priority: "normal", ttl: 43200000, notification: { channelId: "new_episodes", color: "#FF4757", icon: "ic_notification_icon" } },
    }), app);
    await stateRef.set({ last: today, bad: [...bad].slice(-20) }, { merge: true });
  }
  console.log(`${DRY ? "DRY RUN: " : ""}${people} people with alerts on, ${sent} alerts ${DRY ? "would be " : ""}sent, ${failed} failed, ${skipped} already sent today.`);
}

if (import.meta.url === `file://${process.argv[1]}`) main().catch((e) => { console.error("Alerts failed:", e.message); process.exit(1); });
