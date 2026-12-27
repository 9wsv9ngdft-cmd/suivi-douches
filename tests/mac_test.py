"""Programme du Mac : mêmes réponses que le serveur Cloudflare, copie de l'historique, protections. python3 tests/mac_test.py"""
import json, os, sys, tempfile, threading, unittest, urllib.error, urllib.request
from urllib.parse import quote
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "mac"))
import douches as D

T = 1798400000000
MIN = 60000
CFG = {"flow": 10, "deduct": 3, "cost": 0.01, "sup": {"name": "Éric", "salt": "x", "hash": "y"},
       "members": [{"id": "eric", "name": "Éric", "color": "#000", "dev": "iPhone d'Éric"}, {"id": "lea", "name": "Léa", "color": "#111"}]}


def douche(i, who="lea", start=T, demo=False):
    return {"id": i, "who": who, "name": who, "start": start, "end": start + 10 * MIN, "bathMs": 10 * MIN,
            "waterMs": 7 * MIN, "mode": "estimée", "liters": 70, "cost": 0.7, "demo": demo, "cuts": 0}


class Essai(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = D.Douches(self.t.name)

    def test_porte(self):
        b = self.d.badge
        self.assertIn("C'est parti, Éric", b("Éric", now=T))
        self.assertIn("Déjà noté", b("Éric", now=T + 5000))
        self.assertRegex(b("eric", now=T + 14 * MIN), r"Fini, Éric ! 14 min .* 110 L .*1,10 €")
        e = self.d.etat()
        self.assertEqual((len(e["sess"]), e["act"], e["sess"][0]["mode"]), (1, {}, "estimée"))
        self.assertEqual(D.Douches(self.t.name).etat(), e)                       # relu après un redémarrage
        self.assertEqual(len(os.listdir(os.path.join(self.t.name, "copies"))), 1)

    def test_siri(self):
        b = lambda e, m: self.d.badge("Léa", e, now=T + int(m * MIN))
        self.assertIn("Rien à arrêter", b("off", 0))
        b("", 0)
        self.assertIn("Bonne douche", b("1", 2))
        self.assertIn("Déjà noté", b("1", 2.05))
        self.assertIn("tourne déjà", b("on", 3))
        self.assertIn("Eau coupée : 3 min sous l'eau, environ 30 L", b("1", 5))
        self.assertRegex(b("on", 6), r"Eau remise, Léa ! .* 30 L")
        self.assertIn("Eau coupée : 5 min", b("off", 8))
        fin = b("", 12)
        self.assertIn("environ 50 L", fin)
        self.assertIn("coupé l'eau une fois", fin)

    def test_iphone_inconnu_puis_relie(self):
        self.d.appliquer({"op": "setCfg", "cfg": json.loads(json.dumps(CFG))})
        self.assertIn("C'est parti, Éric", self.d.badge(dev="iPhone d'Éric", now=T))
        self.assertIn("C'est parti, Léa", self.d.badge(dev="iPhone de Léa", now=T))
        self.assertIn("Nouvel iPhone", self.d.badge(dev="Tom's iPhone", now=T))
        self.assertEqual(self.d.etat()["cfg"]["members"][2]["name"], "Tom")
        self.d.appliquer({"op": "merge", "from": "tom", "to": "lea"})
        self.assertIn("Fini, Léa", self.d.badge(dev="Tom's iPhone", now=T + 10 * MIN))

    def test_copie_de_cloudflare(self):
        src = {"cfg": json.loads(json.dumps(CFG)), "act": {"lea": {"start": T}}, "sess": [douche("a"), douche("b", "eric", T + 60 * MIN)]}
        self.assertEqual(self.d.recopier(src), 2)
        e = self.d.etat()
        self.assertEqual((e["cfg"], e["act"], len(e["sess"])), (CFG, {}, 2))
        self.assertEqual(self.d.recopier(src), 0)
        self.d.appliquer({"op": "del", "id": "a"})
        self.assertEqual(self.d.recopier(src), 0)                                # effacée ici : ne revient pas
        self.d.badge("Léa", now=T + 200 * MIN); self.d.badge("Léa", now=T + 210 * MIN)
        src["sess"] += [douche("c", start=T + 201 * MIN),                         # badgée des deux côtés
                        douche("d", "tom", T + 300 * MIN)]
        src["cfg"]["members"].append({"id": "tom", "name": "Tom", "color": "#222"})
        self.assertEqual(self.d.recopier(src), 1)
        self.assertEqual([m["name"] for m in self.d.etat()["cfg"]["members"]], ["Éric", "Léa", "Tom"])
        with self.assertRaises(ValueError):
            self.d.recopier({"error": "cle"})
        self.assertEqual(len(self.d.etat()["sess"]), 3)

    def test_badge_avant_la_premiere_copie(self):
        self.d.badge("Zoé", now=T)
        self.d.recopier({"cfg": CFG, "sess": []})
        c = self.d.etat()["cfg"]
        self.assertEqual(([m["id"] for m in c["members"]], c["sup"]["name"]), (["eric", "lea", "zoe"], "Éric"))

    def test_ecran(self):
        self.assertEqual(self.d.ecran(T), {"busy": [], "since": 0, "last": None, "today": 0})
        self.d.recopier({"cfg": CFG, "sess": [douche("a"), douche("x", demo=True, start=T + MIN * 5)]})
        self.d.badge("Éric", now=T + 20 * MIN)
        self.assertEqual(self.d.ecran(T + 25 * MIN), {"busy": ["Éric"], "since": 5, "today": 1,
                         "last": {"who": "Léa", "ago": 15, "min": 10, "l": 70}})

    def test_donnees_abimees_jamais_ecrasees(self):
        with open(self.d.fichier, "w") as f:
            f.write("{abc")
        with self.assertRaises(ValueError):
            D.Douches(self.t.name)

    def test_reseau(self):
        D.Page.douches = self.d
        s = D.ThreadingHTTPServer(("127.0.0.1", 0), D.Page)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close); self.addCleanup(s.shutdown)
        ici = f"http://127.0.0.1:{s.server_port}"
        def aller(ch, corps=None, **h):
            r = urllib.request.Request(ici + ch, data=corps, headers={k.replace("_", "-"): v for k, v in h.items()})
            try:
                with urllib.request.urlopen(r) as x:
                    return x.status, x.read().decode()
            except urllib.error.HTTPError as x:
                return x.code, ""
        self.assertIn("C'est parti, Léa", aller("/douches/badge?qui=" + quote("Léa"))[1])
        st = json.loads(aller("/douches", json.dumps({"op": {"op": "add", "s": douche("z")}}).encode(), Origin=ici)[1])
        self.assertEqual(st["sess"][0]["id"], "z")
        for h in ({"Origin": "https://ailleurs.example"}, {"Sec_Fetch_Site": "cross-site"}, {"Host": "ailleurs.example"}):
            self.assertEqual(aller("/douches", **h)[0], 403)
        self.assertEqual(aller("/douches", b"pas du json")[0], 400)
        self.assertEqual(aller("/douches", b"[]")[0], 200)
        for ch in ("/donnees.json", "/../donnees.json", "/polices/../douches.py", "/douches.py"):
            self.assertEqual(aller(ch)[0], 404)


unittest.main()
