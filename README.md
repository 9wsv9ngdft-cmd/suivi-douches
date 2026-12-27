# Suivi Douches

Suivi familial de la salle de bain et de la consommation d'eau des douches, déclenché par cartes NFC (Raccourcis iPhone). Les données sont partagées entre tous les téléphones grâce à un petit serveur C## 1. Le serveur familial

Les données passent par le Worker Cloudflare de Wouaf Balades (`wouaf-notifs`, routes `/douches`, données à part sous `dch:`), qui se déploie tout seul depuis le dépôt `wouaf-balades`. Rien à configurer.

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

## Mise à jour des téléphones

`index.html` contient `const APP_VERSION`. L'appli relit sa page à l'ouverture et au retour, et se recharge si le numéro a changé.
Le hook `.githooks/pre-commit` change le numéro à chaque commit de `index.html` : dans un nouveau clone, lancer une fois `git config core.hooksPath .githooks`.

## Sur le Mac de la maison

`mac/douches.py` sert la même appli et garde les douches sur le Mac, sans Internet : `http://<nom du Mac>.local:8101/`, Wi-Fi de la maison seulement, sans mot de passe.
Installer ou mettre à jour : `sh mac/installer.sh` (service `fr.maison.douches`, données dans `~/.douches`, une copie par jour dans `~/.douches/copies`).

- La page ouverte en `http` parle au Mac ; en `https` (GitHub Pages), au serveur Cloudflare, comme avant.
- Pendant l'essai, le Mac recopie toutes les 5 minutes les douches notées chez Cloudflare (jamais l'inverse). Pour arrêter : créer `~/.douches/SANS_COPIE` et relancer le service.
- Écran de la maison : `/douches/ecran.json`, même forme que `dch` dans `/ecran.json` du Worker.
- Tests : `python3 tests/mac_test.py` et `node tests/mac_page.cjs` (Playwright).
