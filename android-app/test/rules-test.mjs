// Checks the jewdioMoves rules from outside, the way anyone on the internet could try.
const P = "learning-tracker-ca12f";
const base = `https://firestore.googleapis.com/v1/projects/${P}/databases/(default)/documents`;
const out = [];
const t = async (name, expectOk, p) => { const r = await p; const ok = expectOk ? r.status === 200 : r.status !== 200; out.push([ok ? "PASS" : "FAIL", name, r.status]); console.log(ok ? "PASS" : "FAIL", "-", name, "→", r.status); return r; };
// No sign-in: this is exactly what any stranger on the internet could try.
const H = { "Content-Type": "application/json" };
const rnd = () => [...crypto.getRandomValues(new Uint8Array(24))].map((b) => b.toString(16).padStart(2, "0")).join("");
const code = rnd(), wrong = rnd();
const body = (v) => JSON.stringify({ fields: { data: { stringValue: v }, at: { integerValue: String(Date.now()) }, expireAt: { timestampValue: new Date(Date.now() + 86400000).toISOString() } } });
await t("Save a move with a real code", true, fetch(`${base}/jewdioMoves/${code}?currentDocument.exists=false`, { method: "PATCH", headers: H, body: body("robot test") }));
await t("List all saved moves (must be refused)", false, fetch(`${base}/jewdioMoves`, { headers: H }));
await t("Search saved moves (must be refused)", false, fetch(`${base}:runQuery`, { method: "POST", headers: H, body: JSON.stringify({ structuredQuery: { from: [{ collectionId: "jewdioMoves" }], limit: 5 } }) }));
await t("Save extra fields someone could misuse (must be refused)", false, fetch(`${base}/jewdioMoves/${rnd()}?currentDocument.exists=false`, { method: "PATCH", headers: H, body: JSON.stringify({ fields: { data: { stringValue: "x" }, at: { integerValue: "1" }, expireAt: { timestampValue: new Date().toISOString() }, admin: { booleanValue: true } } }) }));
await t("Save a move that lasts longer than 1 hour (must be refused)", false, fetch(`${base}/jewdioMoves/${rnd()}?currentDocument.exists=false`, { method: "PATCH", headers: H, body: JSON.stringify({ fields: { data: { stringValue: "x" }, at: { integerValue: String(Date.now()) }, expireAt: { timestampValue: new Date(Date.now() + 5 * 86400000).toISOString() } } }) }));
await t("Look at other Jewdio data (must be refused)", false, fetch(`${base}/kosherUsers`, { headers: H }));
await t("Search all collections for moves (must be refused)", false, fetch(`${base}:runQuery`, { method: "POST", headers: H, body: JSON.stringify({ structuredQuery: { from: [{ collectionId: "jewdioMoves", allDescendants: true }], limit: 5 } }) }));
await t("Change an existing move (must be refused)", false, fetch(`${base}/jewdioMoves/${code}?updateMask.fieldPaths=data`, { method: "PATCH", headers: H, body: body("changed") }));
await t("Overwrite an existing move (must be refused)", false, fetch(`${base}/jewdioMoves/${code}`, { method: "PATCH", headers: H, body: body("overwritten") }));
await t("Read with the wrong code (must get nothing)", false, fetch(`${base}/jewdioMoves/${wrong}`, { headers: H }));
await t("Delete with the wrong code (must do nothing)", false, fetch(`${base}/jewdioMoves/${wrong}?currentDocument.exists=true`, { method: "DELETE", headers: H }));
await t("Save with a short/guessable code (must be refused)", false, fetch(`${base}/jewdioMoves/abc123?currentDocument.exists=false`, { method: "PATCH", headers: H, body: body("x") }));
const g = await t("Read with the exact code", true, fetch(`${base}/jewdioMoves/${code}`, { headers: H }));
const d = await g.json(); console.log("   content unchanged:", d.fields && d.fields.data.stringValue === "robot test");
out.push([d.fields && d.fields.data.stringValue === "robot test" ? "PASS" : "FAIL", "Content was not changed by anyone", ""]);
await t("Delete with the exact code", true, fetch(`${base}/jewdioMoves/${code}`, { method: "DELETE", headers: H }));
await t("Gone after delete", false, fetch(`${base}/jewdioMoves/${code}`, { headers: H }));
console.log(out.filter((x) => x[0] === "PASS").length + " / " + out.length + " passed");
