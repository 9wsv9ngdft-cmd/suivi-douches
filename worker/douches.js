// Suivi Douches : le serveur familial (Worker Cloudflare).
// Installé automatiquement depuis GitHub (Cloudflare › Worker › Settings › Build, dossier racine « worker »).
// Réglage à faire une fois : variable SECRÈTE « CLE_FAMILLE » (Settings › Variables and Secrets).
// Stocké : prénoms, heures d'entrée/sortie, durées, litres, coût. Rien d'autre (pas de position, pas d'e-mail).
// Les données sont rangées dans un « Durable Object » : une seule mémoire, toujours à jour pour tous les téléphones.

import { DurableObject } from "cloudflare:workers";

const CORS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type" };
const json = (o, status) => new Response(JSON.stringify(o), { status: status || 200, headers: Object.assign({ "Content-Type": "application/json", "Cache-Control": "no-store" }, CORS) });
const MAX_SESS = 20000;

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
    if (!env.CLE_FAMILLE) return json({ error: "config", message: "Ajoute la variable secrète CLE_FAMILLE dans Cloudflare." }, 500);
    const maison = env.MAISON.get(env.MAISON.idFromName("famille"));
    try {
      if (req.method === "GET") {
        if (url.searchParams.get("k") !== env.CLE_FAMILLE) return json({ error: "cle" }, 403);
        return json(await maison.etat());
      }
      if (req.method === "POST") {
        const txt = await req.text();
        if (txt.length > 400000) return json({ error: "trop_gros" }, 413);
        const b = JSON.parse(txt);
        if (!b || b.k !== env.CLE_FAMILLE) return json({ error: "cle" }, 403);
        await maison.appliquer(b.op);
        return json(await maison.etat());
      }
    } catch (e) {
      return json({ error: String(e && e.message) === "plein" ? "plein" : "serveur" }, 500);
    }
    return json({ error: "methode" }, 405);
  }
};
