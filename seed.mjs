const KEY = "AIzaSyBOGMesB7arLJa3SxAsqnMeVs1LjyZmBsI";
const tok = (await (await fetch(`https://identitytoolkit.googleapis.com/v1/accounts:signUp?key=${KEY}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })).json()).idToken;
const code = [...crypto.getRandomValues(new Uint8Array(24))].map((b) => b.toString(16).padStart(2, "0")).join("");
const r = await fetch(`https://firestore.googleapis.com/v1/projects/my-apps-33331/databases/(default)/documents/jewdioMoves/${code}?currentDocument.exists=false`, { method: "PATCH", headers: { Authorization: "Bearer " + tok, "Content-Type": "application/json" },
  body: JSON.stringify({ fields: { data: { stringValue: "placeholder so the TTL list shows this collection" }, at: { integerValue: String(Date.now()) }, expireAt: { timestampValue: new Date(Date.now() + 3600000).toISOString() } } }) });
console.log("placeholder saved:", r.status);
