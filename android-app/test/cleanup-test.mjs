// Test for tools/cleanup_moves.mjs: one expired fake move, one new fake move, and a snapshot of
// everything else in the database. After the cleanup runs, only the expired fake may be gone.
import { createSign } from "node:crypto";
import { cleanup } from "../../tools/cleanup_moves.mjs";
const sa = JSON.parse(process.env.FIREBASE_SA_LEARNING);
const BASE = "https://firestore.googleapis.com/v1/projects/learning-tracker-ca12f/databases/(default)/documents";
const now = Math.floor(Date.now() / 1000), b = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
const h = b({ alg: "RS256", typ: "JWT" }), c = b({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/datastore", aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3000 });
const T = (await (await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: "grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=" + h + "." + c + "." + createSign("RSA-SHA256").update(h + "." + c).sign(sa.private_key, "base64url") })).json()).access_token;
const H = { Authorization: "Bearer " + T, "Content-Type": "application/json" };
const code = () => [...crypto.getRandomValues(new Uint8Array(24))].map((x) => x.toString(16).padStart(2, "0")).join("");
const results = []; const res = (n, ok, note = "") => { results.push(ok); console.log((ok ? "PASS" : "FAIL") + " - " + n + (note ? "  (" + note + ")" : "")); };

async function snapshot() { // every top-level collection except jewdioMoves: document names + last-change times
  const ids = (await (await fetch(`${BASE}:listCollectionIds`, { method: "POST", headers: H, body: "{}" })).json()).collectionIds || [];
  const snap = {};
  for (const id of ids) { if (id === "jewdioMoves") continue; let page = "", list = [];
    do { const j = await (await fetch(`${BASE}/${id}?pageSize=300&mask.fieldPaths=__none__${page ? "&pageToken=" + page : ""}`, { headers: H })).json();
      for (const d of j.documents || []) list.push(d.name + "@" + d.updateTime); page = j.nextPageToken || ""; } while (page);
    snap[id] = list.sort().join("\n"); }
  return snap;
}
const mk = (id, atMs) => fetch(`${BASE}/jewdioMoves/${id}?currentDocument.exists=false`, { method: "PATCH", headers: H, body: JSON.stringify({ fields: { data: { stringValue: "cleanup test" }, at: { integerValue: String(atMs) }, expireAt: { timestampValue: new Date(atMs + 3600000).toISOString() } } }) });

const expired = code(), fresh = code();
const before = await snapshot();
console.log("Other collections checked:", Object.keys(before).join(", "));
res("Fake expired move saved (2 hours old)", (await mk(expired, Date.now() - 2 * 3600000)).status === 200);
res("Fake new move saved (just now)", (await mk(fresh, Date.now())).status === 200);
const r = await cleanup();
res("Expired fake move was deleted", (await fetch(`${BASE}/jewdioMoves/${expired}`, { headers: H })).status === 404);
res("New fake move was kept", (await fetch(`${BASE}/jewdioMoves/${fresh}`, { headers: H })).status === 200);
const after = await snapshot();
const changed = Object.keys({ ...before, ...after }).filter((k) => before[k] !== after[k]);
res("Nothing else in the database changed", changed.length === 0, changed.length ? "changed: " + changed.join(", ") : Object.keys(before).length + " collections identical");
await fetch(`${BASE}/jewdioMoves/${fresh}`, { method: "DELETE", headers: H }); // remove our test item
console.log(results.filter(Boolean).length + " / " + results.length + " passed");
