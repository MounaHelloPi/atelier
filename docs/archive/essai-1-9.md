> Archivé le 23 décembre 2026. Scénario joué et validé le 12 décembre 2026, avant la planification par le code (ADR 0038) et la connexion (ADR 0034) : les étapes « Demander un plan à l'agent » et l'accès sans mot de passe ne correspondent plus à l'atelier. Pour répéter aujourd'hui : `docs/demo.md`.

# Scénario d'essai de la tâche 1.9 : parcours simple sur le poste de la propriétaire

But : vérifier, sur le poste de la propriétaire et avec Docker, que le parcours simple fonctionne de bout en bout, de l'ordre de fabrication à l'entrée en stock à la boutique (critère de la tâche 1.9, repère du 20 décembre 2026). Durée : environ 60 minutes. Données fictives uniquement.

Rejoué dans Docker le 12 décembre 2026 : toutes les étapes conformes (`docs/CHOIX.md`, section 7). Étapes de pointage réécrites ensuite pour le pointage en deux temps (tâche 3.8).

Le scénario suit `docs/installation.md` (sections 1 à 3) et y ajoute, pour chaque étape, **le résultat attendu** et quelques **essais de refus** : chacun vérifie un critère d'acceptation de l'étape 1. Cocher la colonne ✓ ou noter l'écart dans la grille de la fin.

## 0. Préparation (10 min, une seule fois)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 0.1 | Installer et lancer Docker Desktop (guide §1). `docker compose version` | 2.24 ou plus | |
| 0.2 | *Facultatif :* créer `.env` avec la clé (guide §1.3) | Le fichier s'appelle exactement `.env` | |
| 0.3 | Partir d'une base vide : `docker compose down -v`, puis `docker compose up -d --build` | Pas d'erreur ; `docker compose ps` : atelier `healthy`, boutique `running` | |
| 0.4 | Ouvrir http://localhost:8000 | Page d'accueil « Atelier de confection », menu en haut | |

## Jeu de données de l'essai

- Opérations : `ASSEMB` « Assemblage », `FINIT` « Finition ».
- Article : « Hoodie oversize », fiche : `ASSEMB` 120 s par pièce, puis `FINIT` 60 s par pièce.
- Ouvrières (prénoms fictifs) :

| Code | Prénom | Compétences | Rôle dans l'essai |
|---|---|---|---|
| `C01` | Alpha | Coupe, `ASSEMB` | coupeuse, puis assemblage |
| `C02` | Beta | `ASSEMB`, `FINIT` | assemblage et finition |
| `C03` | Gamma | `FINIT` | **ne pointe pas** : absente, ne doit recevoir aucune carte |

- Ordre : SKU `HOOD-MOL-BLEU-48`, **20 pièces** (deux lots de 10, taille par défaut).

## 1. Saisie (10 min)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 1.1 | **Opérations** : ajouter `ASSEMB` et `FINIT` | Les deux apparaissent dans la liste | |
| 1.2 | *Refus :* ajouter de nouveau le code `ASSEMB` | « Code et nom obligatoires ; le code doit être unique. » | |
| 1.3 | **Articles** : ajouter « Hoodie oversize », ouvrir sa fiche, mettre `ASSEMB` 120 puis `FINIT` 60, **Enregistrer** | Fiche avec les deux opérations dans cet ordre | |
| 1.4 | **Ouvrières** : ajouter `C01`, `C02`, `C03`, puis leurs **Compétences** (tableau ci-dessus) | Trois ouvrières actives | |
| 1.5 | **Ordres** : *refus :* créer un ordre avec le SKU `HOOD-XXX-48` (échéance obligatoire : par exemple le 31 décembre) | « Références inconnues de la boutique : HOOD-XXX-48. L'ordre n'est pas créé. » | |
| 1.6 | Créer l'ordre `HOOD-MOL-BLEU-48`, 20 pièces, même échéance | Ordre « Brouillon », copie de la fiche « modifiable jusqu'au lancement » | |
| 1.7 | Ouvrir l'ordre, **Lancer l'ordre** | État « Lancé » ; « Copie de la fiche (figée au lancement) » | |
| 1.8 | *Fiche figée :* dans la fiche de l'article, passer `FINIT` à 90 s, enregistrer, puis rouvrir l'ordre | L'ordre affiche toujours 60 s pour `FINIT` | |

## 2. Pointage et premier plan (10 min)

Ouvrir **Pointage** dans un deuxième onglet et **Grand écran** dans un troisième.

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 2.1 | *Refus :* code `ZZ99`, **Continuer** | « Code inconnu. Vérifier le code ou demander à la propriétaire. » | |
| 2.2 | `C01` puis `C02` : **Continuer**, **J'arrive** (pas `C03`) | « Bonjour Alpha, arrivée enregistrée à … » ; idem Beta | |
| 2.3 | `C01` une seconde fois | « Bonjour Alpha » ; **J'arrive** n'est plus proposé | |
| 2.4 | Grand écran | Alpha et Beta seulement ; pas de Gamma, aucun code d'ouvrière | |
| 2.5 | **Plan** : **Demander un plan à l'agent** (sans clé : **Faire le plan à la main**, carte de coupe à `C01`) | « Plan proposé, à valider » ; « Ce qui change » montre la carte de coupe affectée à `C01` | |
| 2.6 | **Valider ce plan** ; noter le numéro de la carte de coupe | « Plan suivi (validé) » | |

## 3. Coupe et lots (10 min)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 3.1 | Ordre → **Coupe et lots**, avant toute coupe | « La coupe n'est pas terminée : pointer d'abord la fin de la carte de coupe. » | |
| 3.2 | Au pointage, code `C02` | Aucun lot prévu ; **J'ai fini ce lot** n'est pas proposé | |
| 3.3 | `C01` : la carte de coupe est proposée ; **Je commence**, puis de nouveau `C01` et **J'ai fini ce lot** | « Merci Alpha, lot terminé à … » | |
| 3.4 | *Refus :* Coupe et lots : quantité 20, tailles `10 5` | « Les tailles des lots doivent être des nombres supérieurs à zéro dont le total égale la quantité coupée. » | |
| 3.5 | Quantité 20, tailles `10 10`, **Enregistrer la coupe et créer les lots** | 4 cartes : lots 1 et 2 sur `ASSEMB` et sur `FINIT` ; ordre « En production » | |

## 4. Plan des lots, avec des refus (10 min)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 4.1 | **Faire le plan à la main** : ouvrir la liste des ouvrières d'une carte `FINIT` | Seules `C01` et `C02` sont proposées : `C03`, absente, ne peut pas être choisie | |
| 4.2 | *Refus :* plan manuel : une carte `FINIT` à `C01`, les autres normalement, **Proposer ce plan** | « Plan refusé par la vérification : il n'est pas affiché. » avec « Carte … affectée à C01, qui n'a pas la compétence. » ; sur **Plan**, le plan validé de l'étape 2 reste suivi | |
| 4.3 | **Demander un plan à l'agent** (ou plan manuel correct : `ASSEMB` à `C01`, `FINIT` à `C02`) | Plan proposé ; « Ce qui change » liste les 4 cartes, et « Carte … : C01 → - » pour la carte de coupe terminée, qui sort du plan ; aucune carte à `C03` | |
| 4.3 bis | *Refus :* sous le plan proposé, **Changer l'affectation** : une carte `FINIT`, ouvrière `C03`, rang 0 | « Plan refusé par la vérification : il n'est pas affiché. » avec « Carte … affectée à C03, absente. » ; le plan proposé de 4.3 attend toujours sa validation | |
| 4.4 | **Valider ce plan** | Plan suivi ; grand écran : lot suivant de chaque ouvrière (carte, opération, SKU, pièces) | |
| 4.5 | Grand écran, regard d'ensemble | Ni motif, ni retard, ni note, ni code d'ouvrière, ni échéance | |

## 5. Production et envois (15 min)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 5.1 | Lot 1 `ASSEMB` : code de son ouvrière, **Je commence** | Grand écran : le lot passe en « Lot en cours » | |
| 5.2 | Même ouvrière, de nouveau son code | Son lot en cours ; aucun autre lot ne peut être commencé | |
| 5.3 | Lot 1 `ASSEMB` **J'ai fini ce lot**, puis lot 1 `FINIT` début et fin | « Merci …, lot terminé à … » ; sur l'ordre, « Estimation par pièce » visible et « 1 lot(s) mesuré(s) sur 5 » | |
| 5.4 | Ordre : section **Envois vers la boutique** | « Pièces prêtes à entrer en stock » : tableau avec `HOOD-MOL-BLEU-48` et 10 | |
| 5.5 | *Boutique coupée :* dans le terminal `docker compose stop boutique`, puis **Valider l'envoi** | « La boutique ne répond pas. L'envoi est gardé en attente : le renvoyer plus tard. » ; envoi « En attente » | |
| 5.6 | `docker compose start boutique`, attendre 10 s, **Renvoyer l'envoi en attente** | Envoi « Reçu par la boutique » ; http://localhost:8081/_mock/stock/HOOD-MOL-BLEU-48 affiche `on_hand` à 10 | |
| 5.7 | Recharger la page de l'ordre | Ordre toujours « En production » (10 pièces restent) ; plus d'envoi en attente | |
| 5.8 | Lot 2 : `ASSEMB` puis `FINIT`, début et fin | Pièces prêtes : 10 | |
| 5.9 | **Valider l'envoi** | « Ordre terminé : toutes ses pièces sont entrées en stock à la boutique. » ; état « Terminé » | |
| 5.10 | Stock boutique (même lien qu'en 5.6), **sans redémarrer** | `on_hand` à 20 : aucune pièce en double malgré le renvoi | |
| 5.11 | Pointage : `C01` et `C02` **Je pars** | « Au revoir … » ; grand écran vide : « Personne n'a encore pointé son arrivée. » | |

## 6. Reprise après arrêt (5 min)

| # | Action | Attendu | ✓ |
|---|---|---|---|
| 6.1 | `docker compose stop`, puis `docker compose up -d` | Redémarrage sans erreur | |
| 6.2 | Rouvrir l'ordre | Toujours « Terminé », avec ses deux envois : la base de l'atelier est gardée | |
| 6.3 | Stock boutique | `on_hand` à 0 : normal, la boutique factice oublie tout à chaque démarrage (guide §5) | |

## Résultat

L'essai est **réussi** si toutes les lignes sans « *Refus* » donnent l'attendu et si chaque refus affiche son message sans rien enregistrer. Un écart sur la tablette ou la présentation n'empêche pas la réussite : il va dans la grille.

Grille des écarts (sans nom réel) :

| # de l'étape | Écran | Ce qui a été fait | Ce qui était attendu | Ce qui s'est passé | Bloquant ? |
|---|---|---|---|---|---|
| | | | | | |

À la fin : envoyer la grille à la porteuse du projet ; pour un écart, joindre les dernières lignes de `docker compose logs atelier`.
