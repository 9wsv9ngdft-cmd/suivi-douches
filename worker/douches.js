// Suivi Douches : le serveur familial (Worker Cloudflare). Version 2 : badge NFC sans clé.
// Installé automatiquement depuis GitHub (Cloudflare › Worker › Settings › Build, dossier racine « worker »).
// Clé facultative : variable secrète « CLE_FAMILLE ». Sans elle, le serveur est ouvert (seuls des prénoms et des durées).
// Badge NFC : GET /badge?qui=Prénom (porte) ou /badge?qui=Prénom&eau=1 (douche) → répond une phrase pour la notification.
// Stocké : prénoms, heures d'entrée/sortie, durées, litres, coût. Rien d'autre (pas de position, pas d'e-mail).
// Les données sont rangées dans un « Durable Object » : une seule mémoire, toujours à jour pour tous les téléphones.

import { DurableObject } from "cloudflare:workers";

const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
const json = (o, status) => new Response(JSON.stringify(o), { status: status || 200, headers: Object.assign({ "Content-Type": "application/json", "Cache-Control": "no-store" }, CORS) });
const MAX_SESS = 20000;
const COLORS = ["#0a5f8a","#e8553a","#18a7b5","#8e5bd6","#e0a100","#2f9e5b","#d6457f","#556270"];
const DEF = { flow: 10, deduct: 3, cost: 0.01, members: [] };
const slug = s => (s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "membre").slice(0, 24);
const heure = t => new Intl.DateTimeFormat("fr-FR", { timeZone: "Europe/Paris", hour: "2-digit", minute: "2-digit" }).format(new Date(t)).replace(":", " h ");
const litres = l => Math.round(l) + " L";
const euros = e => e.toLocaleString("fr-FR", { style: "currency", currency: "EUR" });
const txt = (s, status) => new Response(s, { status: status || 200, headers: Object.assign({ "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" }, CORS) });
// même calcul que l'appli : eau mesurée (carte douche) sinon temps en salle de bain moins le forfait
function eauDe(a, c, now) {
  const end = a.end || now;
  if (a.noShower) return { ms: 0, l: 0, mode: "aucune" };
  let w = a.waterMs || 0; if (a.waterStart) w += end - a.waterStart;
  if (w > 0 || a.measured) return { ms: w, l: w / 60000 * c.flow, mode: "mesurée" };
  const ms = Math.max(0, (end - a.start) - c.deduct * 60000);
  return { ms, l: ms / 60000 * c.flow, mode: "estimée" };
}

// vérifie qu'une douche a la bonne forme avant de la garder
function propre(s) {
  if (!s || typeof s !== "object") return null;
  const n = v => (typeof v === "number" && isFinite(v) ? v : 0);
  const id = String(s.id || "").slice(0, 40);
  if (!/^[A-Za-z0-9_-]+$/.test(id)) return null;
  return {
    id, who: String(s.who || "").slice(0, 40), name: String(s.name || "").slice(0, 40),
    start: n(s.start), end: n(s.end), bathMs: n(s.bathMs), waterMs: n(s.waterMs),
    mode: String(s.mode || "").slice(0, 12), liters: n(s.liters), cost: n(s.cost), demo: !!s.demo
  };
}

export class Maison extends DurableObject {
  async badge(qui, eau) {
    const st = this.ctx.storage, now = Date.now();
    const nom = String(qui || "").trim().slice(0, 30);
    if (!nom) return "Il manque le prénom dans le lien (…/badge?qui=Prénom).";
    const cfg = Object.assign({}, DEF, (await st.get("cfg")) || {});
    cfg.members = (cfg.members || []).slice();
    let m = cfg.members.find(x => x.id === slug(nom) || String(x.name).toLowerCase() === nom.toLowerCase());
    if (!m) {
      let id = slug(nom), k = 2; while (cfg.members.some(x => x.id === id)) id = slug(nom) + "-" + k++;
      m = { id, name: nom, color: COLORS[cfg.members.length % COLORS.length] };
      cfg.members.push(m); await st.put("cfg", cfg);
    }
    const act = (await st.get("act")) || {}, a = act[m.id];
    if (!a) {
      act[m.id] = { start: now, waterStart: eau ? now : null, waterMs: 0, measured: !!eau, noShower: false };
      await st.put("act", act);
      return eau ? `🚿 Eau ouverte, ${m.name} ! Chrono lancé à ${heure(now)}.` : `🚿 C'est parti, ${m.name} ! Entrée à ${heure(now)}. Rebadge en sortant.`;
    }
    if (eau) {
      if (a.waterStart) {
        if (now - a.waterStart < 10000) return `Déjà noté, ${m.name} 👍`;
        act[m.id] = Object.assign({}, a, { waterStart: null, waterMs: (a.waterMs || 0) + now - a.waterStart });
        await st.put("act", act);
        return `💧 Eau coupée : ${litres(eauDe(act[m.id], cfg, now).l)} pour l'instant. Badge la porte en sortant.`;
      }
      act[m.id] = Object.assign({}, a, { waterStart: now, measured: true, noShower: false });
      await st.put("act", act);
      return `🚿 Eau ouverte, ${m.name} !`;
    }
    if (now - a.start < 20000) return `Déjà noté, ${m.name} 👍 Rebadge en sortant.`;
    const w = eauDe(Object.assign({}, a, { end: now }), cfg, now);
    const l = Math.round(w.l * 10) / 10, cost = Math.round(w.l * cfg.cost * 100) / 100;
    const s = { id: "s" + now.toString(36) + Math.random().toString(36).slice(2, 6), who: m.id, name: m.name, start: a.start, end: now,
      bathMs: now - a.start, waterMs: Math.round(w.ms), mode: w.mode, liters: l, cost, demo: false };
    const avant = [...(await st.list({ prefix: "s:" })).values()].filter(x => x.who === m.id && x.liters > 0 && !x.demo);
    await st.put("s:" + s.id, s);
    delete act[m.id]; await st.put("act", act);
    const min = Math.round(s.bathMs / 60000);
    let msg = `✅ Fini, ${m.name} ! ${min} min dans la salle de bain, environ ${litres(l)} d'eau chaude (${euros(cost)}).`;
    if (avant.length >= 3 && l > 0) {
      const moy = avant.reduce((t, x) => t + x.liters, 0) / avant.length;
      msg += l <= moy * 0.9 ? ` 🌱 Mieux que ta moyenne (${litres(moy)}) !` : l >= moy * 1.1 ? ` Un peu plus que ta moyenne (${litres(moy)}).` : ` Pile dans ta moyenne.`;
    }
    return msg;
  }
  async etat() {
    const st = this.ctx.storage;
    const [cfg, act, rows] = await Promise.all([st.get("cfg"), st.get("act"), st.list({ prefix: "s:" })]);
    return { cfg: cfg || null, act: act || {}, sess: [...rows.values()] };
  }
  async appliquer(o) {
    const st = this.ctx.storage;
    if (!o || typeof o !== "object") return;
    if (o.op === "setCfg" && o.cfg && typeof o.cfg === "object") {
      if (JSON.stringify(o.cfg).length > 20000) return;
      await st.put("cfg", o.cfg);
    } else if (o.op === "setAct") {
      const a = (await st.get("act")) || {};
      const mid = String(o.mid || "").slice(0, 40);
      if (!mid) return;
      if (o.a && typeof o.a === "object") a[mid] = o.a; else delete a[mid];
      await st.put("act", a);
    } else if (o.op === "add" || o.op === "addMany") {
      const list = (Array.isArray(o.list) ? o.list : [o.s]).map(propre).filter(Boolean).slice(0, 500);
      const nb = (await st.list({ prefix: "s:", limit: MAX_SESS })).size;
      if (nb + list.length > MAX_SESS) throw new Error("plein");
      for (let i = 0; i < list.length; i += 100) {
        const lot = {}; list.slice(i, i + 100).forEach(s => { lot["s:" + s.id] = s; });
        await st.put(lot);
      }
    } else if (o.op === "del" || o.op === "delMany") {
      const ids = (Array.isArray(o.ids) ? o.ids : [o.id]).map(x => "s:" + String(x));
      for (let i = 0; i < ids.length; i += 128) await st.delete(ids.slice(i, i + 128));
    }
  }
}

export default {
  async fetch(req, env) {
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const url = new URL(req.url);
    const maison = env.MAISON.get(env.MAISON.idFromName("famille"));
    const cleOk = k => !env.CLE_FAMILLE || k === env.CLE_FAMILLE;
    if (url.pathname === "/badge") {
      if (!cleOk(url.searchParams.get("k"))) return txt("Clé familiale incorrecte.", 403);
      try { return txt(await maison.badge(url.searchParams.get("qui"), url.searchParams.get("eau") === "1")); }
      catch (e) { return txt("Oups, le serveur n'a pas pu noter ta douche. Réessaie.", 500); }
    }
    try {
      if (req.method === "GET") {
        if (!cleOk(url.searchParams.get("k"))) return json({ error: "cle" }, 403);
        return json(await maison.etat());
      }
      if (req.method === "POST") {
        const txt = await req.text();
        if (txt.length > 400000) return json({ error: "trop_gros" }, 413);
        const b = JSON.parse(txt);
        if (!b || !cleOk(b.k)) return json({ error: "cle" }, 403);
        await maison.appliquer(b.op);
        return json(await maison.etat());
      }
    } catch (e) {
      return json({ error: String(e && e.message) === "plein" ? "plein" : "serveur" }, 500);
    }
    return json({ error: "methode" }, 405);
  }
};
