# Suivi Douches

Suivi familial de la salle de bain et de la consommation d'eau des douches, déclenché par cartes NFC (Raccourcis iPhone). Les données sont partagées entre tous les téléphones grâce à un Google Sheet.

## 1. Le Google Sheet (base partagée, une seule fois)

1. Crée un Google Sheet vide, par exemple « Suivi Douches ».
2. **Extensions → Apps Script**, efface le contenu et colle `apps-script/Code.gs`.
3. Remplace `METS-TA-CLE-ICI` par ta clé secrète (ne la mets jamais sur GitHub).
4. **Déployer → Nouveau déploiement → Application Web** : *Exécuter en tant que* **Moi**, *Qui a accès* **Tout le monde**. Autorise l'accès.
5. Copie l'URL qui finit par `/exec`.

Les passages arrivent dans l'onglet `passages` (lisible et exportable) ; réglages et douches en cours dans l'onglet `etat`.

Après une modification du script : **Déployer → Gérer les déploiements → modifier → Nouvelle version** (l'URL ne change pas).

## 2. L'appli

Ouvre `https://<pseudo>.github.io/suivi-douches/`, va dans **Réglages → Partage familial**, colle l'URL et la clé, puis **Connecter**.
**Copier le lien d'installation** et envoie-le à la famille : chacun l'ouvre une fois dans Safari, puis **Partager → Sur l'écran d'accueil**.

## 3. Les cartes NFC

- **Porte** (obligatoire) : entrée / sortie de la salle de bain.
- **Douche** (optionnelle) : ouverture / fermeture de l'eau, pour une mesure exacte.

Sans la carte douche, l'eau = temps en salle de bain − forfait déshabillage (réglable).

Sur chaque iPhone : **Raccourcis → Automatisation → + → NFC → Scanner** la carte, coche **Exécuter immédiatement**, action **Ouvrir les URL** avec le lien de la personne (copié depuis **Réglages → Cartes NFC**).

Comme une même carte ne peut déclencher qu'une seule automatisation par téléphone, chaque personne scanne la même carte avec *son* lien.
