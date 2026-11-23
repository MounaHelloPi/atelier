# SPEC : système multi-agent pour un atelier de confection

Version de travail du 2026-11-23. Source narrative : le document de vision du projet (liste de décisions ouvertes à la fin).

## 1. Objet et périmètre
- **Entrée :** la responsable atelier reçoit des bobines de tissu et un patron prêt à poser sur le matelas.
- **Sortie :** des pièces contrôlées, repassées, cachetées, entrées en stock, puis synchronisées avec la boutique.
- **Volume de départ :** 40 pantalons ou 15 hoodies par jour, en molleton et en crêpe. Cible : 80 pièces par jour.
- **Effectif :** 12 personnes au maximum (6 au départ : responsable, assistante, 3 en couture, 1 repassage et emballage).
- **Hors périmètre :** conception, patronnage, achats, coûts et prix, optimisation des plans de coupe (phase 2).

## 2. Principes
1. Qualité d'abord, zéro gaspillage de matière et de temps.
2. L'agent propose, l'humain décide.
3. La responsable atelier n'a pas à décider quoi faire ni comment : l'agent envoie le détail de chaque étape. Elle peut signaler une instruction fausse (photo + une ligne de motif) : l'étape est mise en pause et le gérant arbitre.
4. Démarrer simple : un scanner QR 2D USB (mode clavier), un PC, un téléphone, une imprimante, du papier.
5. Les ouvrières n'interagissent pas avec le système, hors leur badge et un coupon à déposer.
6. Responsabilités bornées : celui qui coupe ne fait pas le contrôle final, celui qui nettoie ne valide pas.

## 3. Chaîne de production (15 étapes)
1 Réception matière · 2 Repos et test de rétraction · 3 Plan de coupe (agent, validé par la responsable) · 4 Étalage · 5 Coupe · 6 Contrôle des pièces coupées (assistante) · 7 Numérotation · 8 Constitution du lot et kit complet · 9 Indexation du lot (agent, scan par l'assistante) · 10 Attribution à l'assemblage (agent propose, responsable valide) · 11 Assemblage · 12 Contrôle final (assistante) · 13 Repassage et finition · 14 Étiquetage, pliage, cachet · 15 Entrée en stock et réconciliation.

## 4. Agents (sept, phase 0a)
Orchestrateur · Plan de coupe et matière · Planification · Suivi atelier · Qualité · Présence et heures · Catalogue et publication. Chacun appelle des fonctions validées du backend. Voir les invariants dans `CLAUDE.md`.

## 5. Règles terrain
- Pointage : badge à l'arrivée et au départ ; sortie en cours de journée = scan de sortie puis de retour (durée seule enregistrée, jamais le motif, non payée). Minutes réelles, sans arrondi défavorable.
- Scan oublié : correction manuelle par l'assistante, signalée au gérant si répétée.
- Heures supplémentaires : seulement après approbation préalable du gérant.
- Coupons de lot : déposés par l'ouvrière à la fin de l'opération, scannés par l'assistante lors de trois passages (vers 10 h 30, 14 h, fin de journée). Coupon déjà scanné rejeté.
- Repli en cas de panne : caméra du téléphone, registre papier signé, plan du lendemain imprimé chaque soir.
- Nettoyage planifié par zone (QR de zone, validation visuelle par l'assistante).

## 6. Qualité
Repos du tissu 24 h (48 h si très élastique), test de rétraction par lot de teinture (≈ 3 % : compensation, au-delà prélavage). Lot = 10 pièces. Première pièce validée avant le reste. Contrôle final à 100 % au démarrage. Défauts critiques / majeurs / mineurs. Tolérances ±1 cm (principales), ±0,5 cm (détails). Seuils indicatifs, à affiner en phase 0b.

## 7. Intégration boutique
Contrat `docs/annexes/openapi-atelier.yaml` (0.2.1, référence) : listes de référence, création d'article en brouillon, entrées de stock par lot (idempotentes), lecture des commandes, webhook `order.created` signé. La boutique est seule à décrémenter le stock. Développement contre `tools/boutique-mock/`.

## 8. Phases
- **0a (en cours)** : prototype de la pile technique, données fictives, temps partiel.
- **0b** : pilote réel après le lancement du projet, valeurs mesurées, validations juridiques, choix de l'hébergeur.
- **Jours 1 à 45** : mesure collective. **46 à 90** : accompagnement individuel. **Jour 90** : recalibrage, puis décisions RH sur dossiers datés (phase 2).

## 9. Jalons de la phase 0a
- **J0 Socle** · **J1 QR et documents** · **J2 Pointage et coupons** · **J3 Plan du jour et matière** · **J4 Qualité** · **J5 Intégration boutique** · **J6 Tableau de bord gérant**.

## 10. Critères de fin des jalons
- **J0** : dépôt installable, `pytest` et `ruff` verts, modèle de données et machine à états du lot testés, journal d'événements en ajout seul, générateur de données fictives rejouable.
- **J1** : identifiants opaques préfixés (B badge, L lot, O opération, Z zone) sans donnée personnelle ; QR, fiches de lot, coupons, badges et checklists générés en PDF.
- **J2** : scan clavier fonctionnel, présence et sorties calculées en minutes, coupons scannés avec rejet des doublons, corrections manuelles tracées, repli papier documenté.
- **J3** : plan du jour généré par l'agent (SDK Anthropic, sorties validées), imprimable, signalement d'instruction incorrecte avec pause d'étape, métrage corrigé du retrait.
- **J4** : checklists par article, défauts enregistrés (type, opération, poste), agrégation hebdomadaire proposant les trois causes principales.
- **J5** : client de la boutique conforme au contrat (tests contre le serveur factice et contre l'annexe), récepteur de webhook avec vérification de signature et d'horodatage.
- **J6** : tableau de bord Streamlit en lecture seule (retards, rendement collectif, taux de défauts, coût de l'IA par lot).

## 11. Décisions ouvertes
Voir `docs/planification.md`, section « Décisions ouvertes ».
