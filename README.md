# Suivi Douches

Suivi familial de la salle de bain et de la consommation d'eau des douches, déclenché par cartes NFC (Raccourcis iPhone). Les données sont partagées entre tous les téléphones grâce à un petit serveur C## 1. Le serveur familial (une seule fois)

1. Cloudflare → **Workers & Pages → Create → Import a repository** → `suivi-douches`, dossier racine (*root directory*) : `worker`. Déployer.
2. Dans le Worker **suivi-douches** → **Settings → Variables and Secrets → Add** : type **Secret**, nom `CLE_FAMILLE`, valeur = ta clé familiale (jamais sur GitHub).

Chaque push dans `worker/` met le serveur à jour tout seul. Adresse : `https://suivi-douches.6fgbcr2vtp.workers.dev`.

Données gardées : prénoms, heures d'entrée/sortie, durées, litres, coût. Rien d'autre. Seuls les téléphones qui ont la clé y accèdent.

## 2. L'appli

Ouvre `https://9wsv9ngdft-cmd.github.io/suivi-douches/`, **Réglages → Partage familial**, entre la clé, **Connecter**.
**Copier le lien d'installation** et envoie-le à la famille : chacun l'ouvre une fois dans Safari, puis **Partager → Sur l'écran d'accueil**.

er → Sur l'écran d'accueil**.

## 3. Les cartes NFC

- **Porte** (obligatoire) : entrée / sortie de la salle de bain.
- **Douche** (optionnelle) : ouverture / fermeture de l'eau, pour une mesure exacte.

Sans la carte douche, l'eau = temps en salle de bain − forfait déshabillage (réglable).

Sur chaque iPhone : **Raccourcis → Automatisation → + → NFC → Scanner** la carte, coche **Exécuter immédiatement**, action **Ouvrir les URL** avec le lien de la personne (copié depuis **Réglages → Cartes NFC**).

Comme une même carte ne peut déclencher qu'une seule automatisation par téléphone, chaque personne scanne la même carte avec *son* lien.
