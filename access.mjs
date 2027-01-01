// Which of our existing GitHub keys can reach the my-apps-33331 database (to list/delete old moves)?
import { createSign } from "node:crypto";
async function tokenFor(sa){ const now=Math.floor(Date.now()/1000), b=(o)=>Buffer.from(JSON.stringify(o)).toString("base64url");
  const h=b({alg:"RS256",typ:"JWT"}), c=b({iss:sa.client_email,scope:"https://www.googleapis.com/auth/datastore https://www.googleapis.com/auth/cloud-platform",aud:"https://oauth2.googleapis.com/token",iat:now,exp:now+3000});
  const s=createSign("RSA-SHA256").update(h+"."+c).sign(sa.private_key,"base64url");
  return (await (await fetch("https://oauth2.googleapis.com/token",{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body:"grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion="+h+"."+c+"."+s})).json()).access_token; }
for (const [name, env] of [["FIREBASE_SERVICE_ACCOUNT","A"],["FIREBASE_SA_LEARNING","B"]]) {
  try { const sa = JSON.parse(process.env[env]); const t = await tokenFor(sa);
    const r = await fetch("https://firestore.googleapis.com/v1/projects/my-apps-33331/databases/(default)/documents/jewdioMoves?pageSize=1", { headers: { Authorization: "Bearer " + t } });
    const bill = await fetch("https://cloudbilling.googleapis.com/v1/projects/my-apps-33331/billingInfo", { headers: { Authorization: "Bearer " + t } });
    console.log(name, "project:", sa.project_id, "list my-apps moves:", r.status, "billing info:", bill.status, (await bill.text()).replace(/\s+/g," ").slice(0,160));
  } catch (e) { console.log(name, "error", e.message); }
}
