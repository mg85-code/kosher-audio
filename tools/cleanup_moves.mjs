// Deletes expired one-time moves (jewdioMoves) from the Learning Tracker database.
// Runs a few times a day on GitHub. The access key comes from the GitHub secret FIREBASE_SA_LEARNING,
// never from the code. It only reads and deletes documents in the jewdioMoves collection.
import { createSign } from "node:crypto";

const sa = JSON.parse(process.env.FIREBASE_SA_LEARNING || "{}");
if (!sa.private_key) { console.error("Missing FIREBASE_SA_LEARNING secret"); process.exit(1); }
const PROJECT = "learning-tracker-ca12f";
const BASE = `https://firestore.googleapis.com/v1/projects/${PROJECT}/databases/(default)/documents`;
const COLLECTION = "jewdioMoves";
const MAX_AGE_MS = 3600000; // a move is only valid for one hour

async function accessToken() {
  const now = Math.floor(Date.now() / 1000), b = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const h = b({ alg: "RS256", typ: "JWT" }), c = b({ iss: sa.client_email, scope: "https://www.googleapis.com/auth/datastore", aud: "https://oauth2.googleapis.com/token", iat: now, exp: now + 3000 });
  const s = createSign("RSA-SHA256").update(h + "." + c).sign(sa.private_key, "base64url");
  const r = await fetch("https://oauth2.googleapis.com/token", { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: "grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=" + h + "." + c + "." + s });
  const j = await r.json(); if (!j.access_token) throw new Error("token " + r.status); return j.access_token;
}

export function isExpired(fields, now = Date.now()) {
  const exp = fields && fields.expireAt && Date.parse(fields.expireAt.timestampValue);
  const at = fields && fields.at && Number(fields.at.integerValue);
  if (exp) return exp <= now;
  if (at) return at <= now - MAX_AGE_MS;
  return true; // a move with no dates is broken: remove it
}

export async function cleanup({ dryRun = false } = {}) {
  const T = await accessToken(), H = { Authorization: "Bearer " + T };
  let page = "", seen = 0, deleted = 0, kept = 0;
  const removed = [];
  do {
    const r = await fetch(`${BASE}/${COLLECTION}?pageSize=300&mask.fieldPaths=at&mask.fieldPaths=expireAt${page ? "&pageToken=" + page : ""}`, { headers: H });
    if (!r.ok) throw new Error("list " + r.status + " " + (await r.text()).slice(0, 200));
    const j = await r.json();
    for (const d of j.documents || []) {
      seen++;
      // Safety: only ever touch documents directly inside jewdioMoves.
      if (!d.name.startsWith(`projects/${PROJECT}/databases/(default)/documents/${COLLECTION}/`) || d.name.split("/").length !== 7) continue;
      if (!isExpired(d.fields)) { kept++; continue; }
      if (!dryRun) {
        const del = await fetch(`https://firestore.googleapis.com/v1/${d.name}`, { method: "DELETE", headers: H });
        if (!del.ok) { console.log("could not delete", del.status); continue; }
      }
      deleted++; removed.push(d.name.split("/").pop().slice(0, 6) + "…");
    }
    page = j.nextPageToken || "";
  } while (page);
  console.log(`Saved moves checked: ${seen}. Expired and deleted: ${deleted}. Still valid, kept: ${kept}.`);
  return { seen, deleted, kept, removed };
}

if (import.meta.url === `file://${process.argv[1]}`) cleanup({ dryRun: process.argv.includes("--dry-run") }).catch((e) => { console.error(e.message); process.exit(1); });
