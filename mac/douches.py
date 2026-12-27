#!/usr/bin/env python3
"""Suivi Douches sur le Mac de la maison : sert l'appli et garde les douches, sans Internet.

Même langage que la partie « douches » du serveur Cloudflare (dépôt wouaf-balades) : la même page marche avec les deux.
Python seul, rien à installer. Wi-Fi de la maison seulement, sans mot de passe.

  GET  /                       l'appli
  GET  /douches                { cfg, act, sess }
  POST /douches { op }         applique l'opération, renvoie l'état
  GET  /douches/badge?dev=<nom de l'iPhone> (ou ?qui=Prénom)   carte NFC de la porte (entrée / sortie)
       &eau=1 (ouvre / coupe), &eau=on, &eau=off               Siri
  GET  /douches/ecran.json     ce qu'affiche l'écran de la maison (même forme que « dch » dans /ecran.json)

Données : ~/.douches/donnees.json, une copie par jour dans ~/.douches/copies.
Pendant l'essai, les douches notées chez Cloudflare sont recopiées ici toutes les 5 minutes (jamais dans l'autre sens).
Pour arrêter cette copie : créer le fichier ~/.douches/SANS_COPIE.
"""

import copy
import ipaddress
import json
import math
import os
import random
import re
import sys
import threading
import time
import unicodedata
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PORT = int(os.environ.get("DOUCHES_PORT", "8101"))
DOSSIER = os.path.expanduser(os.environ.get("DOUCHES_DOSSIER", "~/.douches"))
SOURCE = os.environ.get("DOUCHES_SOURCE", "https://wouaf-notifs.6fgbcr2vtp.workers.dev/douches")
NTFY = os.environ.get("DOUCHES_NTFY", "https://ntfy.sh/")
APP = os.environ.get("DOUCHES_APP", os.path.join(os.path.dirname(os.path.abspath(__file__)), "app"))
COPIE_S = 300
COPIES = 60          # copies du jour gardées
MAX = 5000           # douches gardées
MAX_POST = 400000

TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".webmanifest": "application/manifest+json",
         ".woff2": "font/woff2"}

COULEURS = ["#0a5f8a", "#e8553a", "#18a7b5", "#8e5bd6", "#e0a100", "#2f9e5b", "#d6457f", "#556270"]
DEFAUT = {"flow": 10, "deduct": 3, "cost": 0.01, "members": []}
BONJOUR = ["Chrono lancé, l'eau compte sur toi 💧", "Mode éco activé 🌱", "La planète te regarde… gentiment 🌍",
           "Prêt pour un record de rapidité ? ⏱️", "Chaque minute compte : 1 min = ~10 L 💧"]
ASTUCES = ["Couper l'eau pendant le savon = jusqu'à 20 L de gagnés.", "Une douche de 5 min, c'est environ 50 L.",
           "Un pommeau éco divise la conso par deux.", "Un bain, c'est 150 à 200 L : 3 douches courtes !",
           "Une chanson = une douche parfaite (3–4 min) 🎵",
           "Moins d'eau chaude, c'est aussi moins d'énergie pour la chauffer."]


def maintenant():
    return int(time.time() * 1000)


def arrondi(x):
    return math.floor(x + 0.5)


def nombre(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else 0


def slug(s):
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return (re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "membre")[:24]


def euros(e):
    return f"{e:.2f}".replace(".", ",") + " €"


def nom_appareil(d):
    """« iPhone de Léa » / « Léa's iPhone » → « Léa »"""
    s = str(d or "").strip()
    t = re.sub(r"^(l['’]\s*)?(iphone|ipad)\s+(de\s+|d['’]\s*)", "", s, flags=re.I)
    t = re.sub(r"['’]s\s+(iphone|ipad)\b.*$", "", t, flags=re.I).strip()
    return (t or s)[:30]


def eau(a, cfg, now):
    """Eau mesurée (Siri), sinon temps dans la salle de bain moins le forfait."""
    fin = a.get("end") or now
    if a.get("noShower"):
        return 0, 0, "aucune"
    w = a.get("waterMs") or 0
    if a.get("waterStart"):
        w += fin - a["waterStart"]
    if w > 0 or a.get("measured"):
        return w, w / 60000 * cfg["flow"], "mesurée"
    ms = max(0, (fin - a["start"]) - cfg["deduct"] * 60000)
    return ms, ms / 60000 * cfg["flow"], "estimée"


def commentaire(l, cfg):
    o, r = cfg.get("orange") or 50, cfg.get("red") or 80
    if l <= 0:
        return "Pas d'eau, pas de souci 🌱"
    if l < o * 0.8:
        return "🌱 Champion éco ! La planète dit merci."
    if l < o:
        return "🌍 Bien joué, douche raisonnable."
    if l < r:
        return f"🔶 Ça commence à faire : {arrondi(l / 1.5)} bouteilles d'eau."
    b = f"{l / 150:.1f}".replace(".", ",").replace(",0", "")
    return f"🔴 Grosse douche : {b} baignoire. Demain, on vise 2 min de moins ?"


def propre(s):
    if not isinstance(s, dict):
        return None
    i = str(s.get("id") or "")[:40]
    if not re.fullmatch(r"[A-Za-z0-9_-]+", i):
        return None
    r = {"id": i, "who": str(s.get("who") or "")[:40], "name": str(s.get("name") or "")[:40],
         "mode": str(s.get("mode") or "")[:12], "demo": bool(s.get("demo"))}
    for k in ("start", "end", "bathMs", "waterMs", "liters", "cost", "cuts"):
        r[k] = nombre(s.get(k))
    return r


class Douches:
    def __init__(self, dossier):
        self.dossier = dossier
        self.fichier = os.path.join(dossier, "donnees.json")
        self.verrou = threading.RLock()
        os.makedirs(os.path.join(dossier, "copies"), mode=0o700, exist_ok=True)
        # vus : douches déjà recopiées de Cloudflare (une douche effacée ici ne revient pas) ; alias : membres regroupés ici
        self.d = {"cfg": None, "act": {}, "sess": [], "vus": [], "alias": {}}
        if os.path.exists(self.fichier):
            with open(self.fichier, encoding="utf-8") as f:   # illisible = on s'arrête, plutôt que de repartir de zéro
                self.d.update(json.load(f))

    def garder(self):
        txt = json.dumps(self.d, ensure_ascii=False)
        jour = os.path.join(self.dossier, "copies", time.strftime("%Y-%m-%d") + ".json")
        for chemin in (self.fichier, jour):
            with open(chemin + ".tmp", "w", encoding="utf-8") as f:
                f.write(txt)
                f.flush()
                os.fsync(f.fileno())
            os.replace(chemin + ".tmp", chemin)
        vieux = sorted(x for x in os.listdir(os.path.dirname(jour)) if x.endswith(".json"))[:-COPIES]
        for x in vieux:
            os.remove(os.path.join(os.path.dirname(jour), x))

    def etat(self):
        with self.verrou:
            return copy.deepcopy({k: self.d[k] for k in ("cfg", "act", "sess")})

    # ---------- l'appli ----------
    def appliquer(self, o):
        if not isinstance(o, dict):
            return
        with self.verrou:
            d, op = self.d, o.get("op")
            if op == "setCfg":
                c = o.get("cfg")
                if not (isinstance(c, dict) and isinstance(c.get("members"), list) and len(json.dumps(c)) < 20000):
                    return
                d["cfg"] = c
            elif op == "setAct":
                mid = str(o.get("mid") or "")[:40]
                if not mid:
                    return
                if isinstance(o.get("a"), dict) and nombre(o["a"].get("start")):
                    d["act"][mid] = o["a"]
                else:
                    d["act"].pop(mid, None)
            elif op in ("add", "addMany"):
                liste = o.get("list") if isinstance(o.get("list"), list) else [o.get("s")]
                self.ajouter([s for s in map(propre, liste[:500]) if s])
            elif op == "merge":
                self.regrouper(o.get("from"), o.get("to"))
            elif op in ("del", "delMany"):
                ids = {str(i) for i in (o.get("ids") if isinstance(o.get("ids"), list) else [o.get("id")])}
                d["sess"] = [s for s in d["sess"] if s["id"] not in ids]
            else:
                return
            self.garder()

    def ajouter(self, liste):
        ids = {s["id"] for s in self.d["sess"]}
        for s in liste:
            if s["id"] not in ids:
                ids.add(s["id"])
                self.d["sess"].append(s)
        self.d["sess"].sort(key=lambda s: s["start"])
        self.d["sess"] = self.d["sess"][-MAX:]

    def regrouper(self, de, vers):
        cfg = self.d["cfg"] or {}
        f = next((m for m in cfg.get("members", []) if m["id"] == de), None)
        t = next((m for m in cfg.get("members", []) if m["id"] == vers), None)
        if not f or not t or f is t:
            return
        if f.get("dev"):
            t["dev"] = f["dev"]
        cfg["members"] = [m for m in cfg["members"] if m is not f]
        for s in self.d["sess"]:
            if s["who"] == f["id"]:
                s["who"], s["name"] = t["id"], t["name"]
        a = self.d["act"].pop(f["id"], None)
        if a:
            self.d["act"].setdefault(t["id"], a)
        self.d["alias"][f["id"]] = t["id"]

    # ---------- la carte NFC et Siri ----------
    def badge(self, qui="", eau_p="", dev="", now=None):
        now = now or maintenant()
        avec_eau = eau_p in ("1", "on", "off")
        dev, qui = str(dev or "").strip()[:60], str(qui or "").strip()[:30]
        nom = qui or (nom_appareil(dev) if dev else "")
        if not nom:
            return "Il manque le prénom ou le nom de l'iPhone dans le lien."
        with self.verrou:
            cfg = copy.deepcopy({**DEFAUT, **(self.d["cfg"] or {})})
            ms = cfg["members"]
            m = next((x for x in ms if dev and not qui and x.get("dev") == dev), None) or \
                next((x for x in ms if x["id"] == slug(nom) or str(x["name"]).lower() == nom.lower()), None)
            if not m:
                i, k = slug(nom), 2
                while any(x["id"] == i for x in ms):
                    i, k = f"{slug(nom)}-{k}", k + 1
                m = {"id": i, "name": nom, "color": COULEURS[len(ms) % len(COULEURS)]}
                if dev and not qui:
                    m.update(auto=True, at=now)   # iPhone inconnu : l'appli ouverte juste après le relie à son prénom
                ms.append(m)
            if dev and not qui:
                m["dev"] = dev
            if cfg != self.d["cfg"]:
                self.d["cfg"] = cfg
            msg, push = self.passage(m, cfg, eau_p, avec_eau, now)
            self.garder()
        if push:
            threading.Thread(target=pousser, args=(cfg, *push), daemon=True).start()
        return msg

    def passage(self, m, cfg, eau_p, avec_eau, now):
        act, nom = self.d["act"], m["name"]
        a = act.get(m["id"])
        ntfy = cfg.get("ntfy") or {}
        if not a:
            if eau_p == "off":
                return f"Tu n'étais pas noté dans la salle de bain, {nom}. Rien à arrêter.", None
            act[m["id"]] = {"start": now, "waterStart": now if avec_eau else None, "waterMs": 0,
                            "measured": avec_eau, "noShower": False}
            h = time.localtime(now / 1000)
            push = ("Douche", f"🚿 {nom} entre dans la salle de bain ({h.tm_hour:02d} h {h.tm_min:02d}).", "low") \
                if ntfy.get("start") else None
            if m.get("auto") and now - (m.get("at") or 0) < 60000:
                return ("👋 Nouvel iPhone ! Ouvre l'appli Suivi Douches maintenant, une seule fois : elle saura que c'est toi. "
                        "🚿 Chrono lancé, rebadge en sortant."), push
            if avec_eau:
                return f"🚿 Bonne douche, {nom} ! {random.choice(BONJOUR)}", push
            return f"🚿 C'est parti, {nom} ! {random.choice(BONJOUR)} Rebadge en sortant.", push
        if avec_eau:
            return self.robinet(m["id"], nom, a, cfg, eau_p, now), None
        if now - a["start"] < 20000:
            return f"Déjà noté, {nom} 👍 Rebadge en sortant.", None

        ms, litres, mode = eau(dict(a, end=now), cfg, now)
        l, cout = arrondi(litres * 10) / 10, arrondi(litres * cfg["cost"] * 100) / 100
        coupes = (a.get("cuts") or 0) if a.get("waterStart") else max(0, (a.get("cuts") or 0) - 1)
        duree = now - a["start"]
        avant = [s["liters"] for s in self.d["sess"] if s["who"] == m["id"] and s["liters"] > 0 and not s.get("demo")]
        self.ajouter([{"id": f"m{now:x}{random.randrange(16**4):04x}", "who": m["id"], "name": nom, "start": a["start"],
                       "end": now, "bathMs": duree, "waterMs": arrondi(ms), "mode": mode, "liters": l, "cost": cout,
                       "demo": False, "cuts": coupes}])
        del act[m["id"]]
        minutes = arrondi(duree / 60000)
        msg = (f"✅ Fini, {nom} ! {minutes} min dans la salle de bain, environ {arrondi(l)} L d'eau chaude "
               f"({euros(cout)}). {commentaire(l, cfg)}")
        if len(avant) >= 3 and l > 0:
            moy = sum(avant) / len(avant)
            msg += f" 👏 {arrondi(moy - l)} L économisés par rapport à ta moyenne !" if l <= moy * 0.9 else \
                f" Un peu plus que ta moyenne ({arrondi(moy)} L)." if l >= moy * 1.1 else " Pile dans ta moyenne."
        trop, push = l >= (cfg.get("red") or 80), None
        if ntfy.get("mode") == "all" or (ntfy.get("mode") == "over" and trop):
            push = ("Douche longue" if trop else "Douche finie",
                    f"{'🔴' if trop else '✅'} {nom} : {minutes} min, ~{arrondi(l)} L ({euros(cout)})"
                    + (f", eau coupée {coupes}×" if coupes else "") + ".", "high" if trop else "default")
        if coupes > 0:
            msg += f" 🌱 Tu as coupé l'eau {'une fois' if coupes == 1 else f'{coupes} fois'} pendant la douche : bravo !"
        return msg + " 💡 " + random.choice(ASTUCES), push

    def robinet(self, mid, nom, a, cfg, eau_p, now):
        if eau_p == "on" and a.get("waterStart"):
            return f"L'eau tourne déjà, {nom} 👍"
        if eau_p == "off" and not a.get("waterStart"):
            return f"L'eau est déjà coupée, {nom} 👍" if a.get("measured") else \
                f"L'eau n'était pas notée comme ouverte, {nom}."
        if a.get("waterStart"):
            if eau_p != "off" and now - a["waterStart"] < 10000:
                return f"Déjà noté, {nom} 👍"
            b = dict(a, waterStart=None, waterMs=(a.get("waterMs") or 0) + now - a["waterStart"], cuts=(a.get("cuts") or 0) + 1)
            self.d["act"][mid] = b
            return (f"💧 Eau coupée : {arrondi(b['waterMs'] / 60000)} min sous l'eau, environ {arrondi(eau(b, cfg, now)[1])} L. "
                    "🌱 Chaque coupure compte ! Rebadge la porte en sortant.")
        self.d["act"][mid] = dict(a, waterStart=now, measured=True, noShower=False)
        if (a.get("waterMs") or 0) > 0:
            return f"🚿 Eau remise, {nom} ! Le chrono repart (déjà {arrondi(eau(a, cfg, now)[1])} L)."
        return f"🚿 Bonne douche, {nom} ! {random.choice(BONJOUR)}"

    # ---------- l'écran de la maison ----------
    def ecran(self, now=None):
        now = now or maintenant()
        e = self.etat()
        noms = {m["id"]: m["name"] for m in (e["cfg"] or {}).get("members", [])}
        dedans = sorted((k for k, a in e["act"].items() if now - a["start"] < 3 * 3600000), key=lambda k: e["act"][k]["start"])
        vraies = [s for s in e["sess"] if not s.get("demo")]
        jour = time.localtime(now / 1000)[:3]
        der = vraies[-1] if vraies else None
        return {
            "busy": [noms.get(k, k) for k in dedans],
            "since": arrondi((now - e["act"][dedans[0]]["start"]) / 60000) if dedans else 0,
            "last": der and {"who": noms.get(der["who"], der["name"]), "ago": arrondi((now - der["end"]) / 60000),
                             "min": arrondi(der["bathMs"] / 60000), "l": arrondi(der["liters"])},
            "today": sum(time.localtime(s["start"] / 1000)[:3] == jour for s in vraies),
        }

    # ---------- copie de Cloudflare pendant l'essai ----------
    def recopier(self, src):
        """Ajoute les douches de Cloudflare pas encore vues. Renvoie le nombre ajouté. N'efface et n'envoie rien."""
        if not isinstance(src, dict) or not isinstance(src.get("sess"), list):
            raise ValueError("réponse inattendue")
        with self.verrou:
            d, src_cfg = self.d, src.get("cfg") or {}
            avant = json.dumps(d, sort_keys=True)
            if not d.get("reglages_copies") and isinstance(src_cfg.get("members"), list):
                ici, d["cfg"] = (d["cfg"] or DEFAUT)["members"], copy.deepcopy(src_cfg)
                deja = {m["id"] for m in d["cfg"]["members"]}
                d["cfg"]["members"] += [m for m in ici if m["id"] not in deja]
                d["reglages_copies"] = True
            cfg = d["cfg"] = d["cfg"] or copy.deepcopy(DEFAUT)
            la_bas = {m["id"]: m for m in src_cfg.get("members", [])}
            vus, ajout = set(d["vus"]), []
            for s in filter(None, map(propre, src["sess"])):
                if s["id"] in vus:
                    continue
                vus.add(s["id"])
                qui = self.membre(cfg, d["alias"].get(s["who"], s["who"]), la_bas.get(s["who"]), s["name"])
                s["who"], s["name"] = qui["id"], qui["name"]
                # la même douche badgée des deux côtés ne compte qu'une fois
                if not any(x["who"] == s["who"] and abs(x["start"] - s["start"]) < 180000 for x in d["sess"]):
                    ajout.append(s)
            d["vus"] = sorted(vus)[-3 * MAX:]
            self.ajouter(ajout)
            if json.dumps(d, sort_keys=True) != avant:
                self.garder()
            return len(ajout)

    @staticmethod
    def membre(cfg, mid, la_bas, nom):
        for x in cfg["members"]:
            if x["id"] == mid or (la_bas and la_bas.get("dev") and x.get("dev") == la_bas["dev"]):
                return x
        m = copy.deepcopy(la_bas) if la_bas else {"id": mid, "name": nom or mid,
                                                  "color": COULEURS[len(cfg["members"]) % len(COULEURS)]}
        cfg["members"].append(m)
        return m


def pousser(cfg, titre, corps, priorite):
    """Notification du superviseur (ntfy), seulement si elle est allumée dans les réglages. Sans Internet : tant pis."""
    n = cfg.get("ntfy") or {}
    if n.get("mode", "off") == "off" or not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", str(n.get("topic") or "")):
        return
    try:
        urllib.request.urlopen(urllib.request.Request(NTFY + n["topic"], data=corps.encode(), method="POST",
                               headers={"Title": titre, "Priority": priorite, "Tags": "shower"}), timeout=10).close()
    except OSError:
        pass


def copie_en_boucle(douches):
    derniere = None
    while not os.path.exists(os.path.join(DOSSIER, "SANS_COPIE")):
        try:
            req = urllib.request.Request(SOURCE, headers={"User-Agent": "suivi-douches-mac"})
            with urllib.request.urlopen(req, timeout=20) as r:
                n = douches.recopier(json.load(r))
            if n or derniere != "ok":
                print(time.strftime("%Y-%m-%d %H:%M"), f"copie de Cloudflare : {n} douche(s) ajoutée(s)", flush=True)
            derniere = "ok"
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            if derniere != str(e):
                print(time.strftime("%Y-%m-%d %H:%M"), "copie de Cloudflare impossible pour l'instant :", e, flush=True)
            derniere = str(e)
        time.sleep(COPIE_S)


def hote_ok(h):
    """Seulement une adresse de la maison : un site Internet ne peut pas se faire passer pour ce Mac."""
    h = re.sub(r":\d+$", "", h or "").strip("[]").lower().rstrip(".")
    if h == "localhost" or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


class Page(BaseHTTPRequestHandler):
    douches = None
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *a):
        pass

    def rendre(self, corps, type_="application/json; charset=utf-8", statut=200, cache="no-store"):
        if isinstance(corps, (dict, list)):
            corps = json.dumps(corps, ensure_ascii=False)
        if isinstance(corps, str):
            corps = corps.encode()
        self.send_response(statut)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def refuse(self):
        """Une page d'un autre site, ouverte sur un téléphone de la maison, ne peut ni lire ni badger."""
        o = self.headers.get("Origin")
        if hote_ok(self.headers.get("Host")) and self.headers.get("Sec-Fetch-Site") != "cross-site" \
                and (not o or urlsplit(o).netloc == self.headers.get("Host")):
            return False
        self.close_connection = True
        self.rendre({"error": "refuse"}, statut=403)
        return True

    def do_GET(self):
        if self.refuse():
            return
        u = urlsplit(self.path)
        if u.path == "/douches/badge":
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                self.rendre(self.douches.badge(q.get("qui"), q.get("eau", ""), q.get("dev")), "text/plain; charset=utf-8")
            except Exception as e:
                print("badge :", repr(e), file=sys.stderr, flush=True)
                self.rendre("Oups, le Mac n'a pas pu noter ta douche. Réessaie.", "text/plain; charset=utf-8", 500)
        elif u.path == "/douches":
            self.rendre(self.douches.etat())
        elif u.path == "/douches/ecran.json":
            self.rendre(self.douches.ecran())
        else:
            self.fichier("index.html" if u.path == "/" else u.path[1:])

    do_HEAD = do_GET

    def fichier(self, nom):
        ext = os.path.splitext(nom)[1]
        if not re.fullmatch(r"(polices/)?[A-Za-z0-9-]+\.[a-z0-9]+", nom) or ext not in TYPES:
            return self.rendre({"error": "route"}, statut=404)
        try:
            with open(os.path.join(APP, nom), "rb") as f:
                self.rendre(f.read(), TYPES[ext], cache="max-age=86400" if ext == ".woff2" else "no-store")
        except FileNotFoundError:
            self.rendre({"error": "route"}, statut=404)

    def do_POST(self):
        if self.refuse():
            return
        self.close_connection = True
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if urlsplit(self.path).path != "/douches":
            return self.rendre({"error": "route"}, statut=404)
        if not 0 < n <= MAX_POST:
            return self.rendre({"error": "trop_gros"}, statut=413)
        try:
            b = json.loads(self.rfile.read(n))
            self.douches.appliquer(b.get("op") if isinstance(b, dict) else None)
        except ValueError:
            return self.rendre({"error": "json"}, statut=400)
        except Exception as e:
            print("envoi :", repr(e), file=sys.stderr, flush=True)
            return self.rendre({"error": "serveur"}, statut=500)
        self.rendre(self.douches.etat())


def main():
    os.umask(0o077)
    Page.douches = Douches(DOSSIER)
    if SOURCE:
        threading.Thread(target=copie_en_boucle, args=(Page.douches,), daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Page).serve_forever()


if __name__ == "__main__":
    main()
