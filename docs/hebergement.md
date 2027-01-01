# Mettre l'atelier d'essai sur internet

Pour l'essayer depuis un téléphone ou un autre ordinateur, poste éteint. **Données fictives seulement** (ADR 0057). Coût : 0 $, hors clé API. Durée : environ 20 minutes, dont 10 d'attente.

## 1. La base, chez Neon
1. Ouvrir https://console.neon.tech et créer un projet `atelier` : PostgreSQL 17, région **AWS Europe (Frankfurt)**.
2. Cliquer **Connect** et copier l'adresse, qui commence par `postgresql://`. Elle contient un mot de passe : ne la coller que dans Render.

## 2. La clé de l'assistant, chez Anthropic
1. Sur https://platform.claude.com, créer un espace de travail (*workspace*) `atelier-en-ligne`, puis une clé dans cet espace.
2. Dans **Spend limits**, « Workspace limits », choisir cet espace et fixer un plafond mensuel, par exemple 2 $.
3. Dans **Billing**, vérifier que la recharge automatique (*auto-reload*) est coupée.

## 3. L'atelier, chez Render
1. Ouvrir https://dashboard.render.com, **New**, **Blueprint**, puis connecter le dépôt `atelier`, branche `master`.
2. Coller l'adresse de Neon dans `DATABASE_URL` et la clé dans `ANTHROPIC_API_KEY`.
3. Vérifier que la formule est **Free**, puis **Deploy Blueprint**. Le premier démarrage prend une dizaine de minutes : l'atelier se remplit.

## 4. Le mot de passe
1. Dans Render, service `atelier`, **Environment** : copier la valeur de `ATELIER_SETUP_CODE`.
2. Ouvrir l'adresse en `onrender.com` affichée en haut du service, coller le code et choisir un mot de passe long, différent de celui du poste.

## Bon à savoir
- **Réveil :** après 15 minutes sans visite, l'atelier s'endort. La première page met alors environ deux minutes.
- **Pointage et grand écran** demandent la connexion, contrairement au poste.
- **« Trop d'essais ratés » :** attendre 15 minutes.
- **Les deux ateliers sont séparés :** rien ne passe du poste à internet.
- **Mise à jour :** automatique après chaque fusion dans `master`, si la CI est verte.
- **Repartir de zéro, ou mot de passe oublié :** dans Neon, créer une base neuve, mettre son adresse dans `DATABASE_URL` sur Render, et refaire l'étape 4.
- **Assistant de secours gratuit** (facultatif, ADR 0063) : dans Render, **Environment**, ajouter `ATELIER_GEMINI_API_KEY` ou `ATELIER_NVIDIA_API_KEY`. Un atelier déjà en ligne ne la demande pas tout seul.
- **Arrêter :** dans Render, **Suspend**. Clé perdue ou montrée à quelqu'un : la supprimer chez Anthropic.
