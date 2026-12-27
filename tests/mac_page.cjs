// La page servie par le Mac, comme sur l'iPhone (http, donc sans crypto.subtle ni presse-papiers moderne). node tests/mac_page.cjs
const { chromium, devices } = require("playwright"), { spawn } = require("child_process"), assert = require("assert"), fs = require("fs"), os = require("os"), path = require("path"), crypto = require("crypto");
(async () => {
  const racine = path.join(__dirname, ".."), dossier = fs.mkdtempSync(path.join(os.tmpdir(), "douches-")), port = 8191;
  const salt = "abc", now = Date.now();
  fs.writeFileSync(path.join(dossier, "donnees.json"), JSON.stringify({ cfg: { flow: 10, deduct: 3, cost: .01, members: [{ id: "eric", name: "Éric", color: "#0a5f8a" }, { id: "lea", name: "Léa", color: "#e8553a" }],
    sup: { name: "Éric", salt, hash: crypto.createHash("sha256").update(salt + "::codé1").digest("hex") } }, act: {},
    sess: [1, 2, 3].map(i => ({ id: "s" + i, who: "lea", name: "Léa", start: now - i * 864e5, end: now - i * 864e5 + 6e5, bathMs: 6e5, waterMs: 42e4, mode: "estimée", liters: 70, cost: .7, demo: false, cuts: 0 })) }));
  const srv = spawn("python3", [path.join(racine, "mac/douches.py")], { stdio: "inherit", env: { ...process.env, DOUCHES_PORT: port, DOUCHES_DOSSIER: dossier, DOUCHES_SOURCE: "", DOUCHES_APP: racine } });
  const nav = await chromium.launch({ args: ["--host-resolver-rules=MAP mac.local 127.0.0.1", "--no-proxy-server"] });
  try {
    await new Promise(r => setTimeout(r, 1200));
    const ctx = await nav.newContext({ ...devices["iPhone 15"], locale: "fr-FR" }), p = await ctx.newPage(), ici = `http://mac.local:${port}`, dehors = [], erreurs = [];
    p.on("request", r => { if (!r.url().startsWith(ici)) dehors.push(r.url()); });
    p.on("pageerror", e => erreurs.push(e.message));
    await p.goto(ici + "/"); await p.getByText("Données gardées à la maison").waitFor();
    assert.equal(await p.evaluate(() => isSecureContext), false);
    await p.locator('[data-a="me"][data-m="eric"]').click();
    await p.locator("#links").getByText("Tes liens personnels, Éric").waitFor();
    assert.equal(await p.locator("#syncBox").isVisible(), false);
    const lien = await p.locator("#links [data-cp]").first().getAttribute("data-cp");
    assert.equal(lien, ici + "/douches/badge?qui=%C3%89ric");
    await p.locator("#links [data-cp]").first().click(); await p.getByText("Lien copié").waitFor();
    await p.locator("#supCode").fill("faux"); await p.locator('[data-a="supUnlock"]').click(); await p.waitForTimeout(200);
    assert.equal(await p.locator("#supCode").isVisible(), true);
    await p.locator("#supCode").fill("codé1"); await p.locator('[data-a="supUnlock"]').click();
    await p.getByText("Superviseur actif : Éric").waitFor();
    assert.match(await (await fetch(`http://127.0.0.1:${port}/douches/badge?qui=%C3%89ric`)).text(), /C'est parti, Éric/);
    await p.reload(); await p.getByText("En direct · Éric").waitFor();
    assert.ok(await p.evaluate(async () => { await document.fonts.ready; return [...document.fonts].filter(f => f.status === "loaded").length >= 2; }));
    if (process.env.CAPTURE) { await p.waitForTimeout(500); await p.screenshot({ path: process.env.CAPTURE }); await p.locator("#links").scrollIntoViewIfNeeded(); await p.locator("#links").screenshot({ path: process.env.CAPTURE.replace(".png", "-liens.png") }); }
    srv.kill(); await p.getByText("Le Mac ne répond pas").waitFor({ timeout: 15000 });
    assert.deepEqual([dehors, erreurs], [[], []]);
    console.log("Page du Mac : tout est bon");
  } finally { await nav.close(); srv.kill(); fs.rmSync(dossier, { recursive: true, force: true }); }
})().catch(e => { console.error(e); process.exit(1); });
