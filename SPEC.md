# SPEC : agent de pilotage d'un atelier de confection

Version du 2026-11-30. Décisions d'architecture : `docs/adr/`. Tâches : `docs/planification.md`.

## 1. Objet et périmètre
- **Cliente cible :** la propriétaire d'un atelier de confection de 12 personnes au maximum. Le premier atelier est un prototype : rien de propre à un atelier n'est écrit en dur.
- **Objectif :** personne n'a à réfléchir à quoi faire maintenant. L'agent propose le plan, la propriétaire décide.
- **Entrée :** un ordre de fabrication saisi par la propriétaire. **Sortie :** des pièces entrées en stock dans la boutique (connecteur facultatif).
- **Hors périmètre :** conception, patronnage, achats, coûts, prix, salaires.
- **Démo :** 15 janvier 2027, sur un poste local (ADR 0017).

## 2. Rôles
- **Propriétaire** (propriétaire-responsable) : saisit les ordres et les dossiers techniques, valide les plans, contrôle, corrige, règle les paramètres.
- **Ouvrières** : tapent leur code pour pointer et pour débuter ou finir un lot.
- Aucun nom en dur. L'agent ne reçoit que des codes d'ouvrières.

## 3. Agent
Un seul agent (ADR 0013), SDK Anthropic direct, Sonnet 5.5 configurable à version fixée. Il construit le plan à partir de règles en français modifiables à l'écran ; le code vérifie le plan ; la propriétaire le valide. Il reformule les imprévus et demande ce qui manque, sans inventer. Invariants : voir `CLAUDE.md`.

## 4. Parcours
### Ordre et dossier technique
- Saisie : quantité par variante, échéance, opérations, urgence éventuelle. Chaque référence (SKU) est vérifiée auprès de la boutique.
- Dossier technique saisi une fois par article (fiche) : liste ordonnée d'opérations choisies dans une liste gérée par la propriétaire, consigne libre, PDF facultatif, temps estimé par pièce pour chaque opération.
- Chaque ordre reçoit une copie modifiable de la fiche, figée au lancement : modifier la fiche ne change pas les ordres en cours.

### Coupe et lots
- La coupe est une carte du plan ; à la fin, la propriétaire saisit la quantité réellement coupée. Réception, repos, rétraction, matelas et contrôle des pièces coupées : non suivis.
- Le code crée les lots (taille par défaut réglable) ; la propriétaire ajuste. Total par étape = quantité coupée.
- Chaque lot sur une opération est une carte de travail suivie.
- Première pièce bloquante : une fois par opération et par commande, la propriétaire la valide ; les autres lots de cette opération attendent, les ouvrières reçoivent d'autres tâches.

### Plan
Voir §3 et ADR 0013 : règles, vérifications du code, validation avec ce qui change, ancien plan suivi tant que le nouveau n'est pas validé, réaffectation à la main si le modèle est en panne.

### Suivi
- Chaque ouvrière tape son code : arrivée, début et fin de lot, départ (ADR 0015).
- Durée réelle à la place de l'estimation après 5 lots de la même opération (réglable), en médiane ; l'estimation reste visible.
- Grand écran : prénom, lot en cours, lot suivant. Jamais de motif, de retard ni de note.
- Imprévus en texte libre : l'agent reformule puis propose un plan ; il demande ce qui manque. Rappel à l'écran de ne pas écrire de nom. Journée « à compléter » exclue de l'évaluation.
- Sortie en cours de journée : code à la sortie et au retour ; durée seule, jamais le motif ; temps déduit du lot en cours. Le lot peut être repris par une autre. L'agent propose un nouveau plan après 30 minutes sans retour (réglable) ; bouton « replanifier » disponible avant.
- La propriétaire corrige les pointages (tracé, motif).
- Consigne fausse : bouton « pause » sur l'opération ; la propriétaire corrige le texte (tracé), l'agent replanifie, elle reprend. Changer les opérations : seulement s'il reste du temps.

### Défauts, retouche et stock
- Liste de types de défauts, chacun avec une classe fixée à l'avance (critique, majeur, mineur). Au contrôle : type, puis « retouche » ou « rebut ».
- Retouche : carte du plan avec temps estimé ; à la fin « vendable » ou « rebut ».
- Pièces conformes envoyées tout de suite ; retouchées envoyées ensuite si vendables ; ordre « partiellement livré » entre-temps.
- Chaque envoi est validé par la propriétaire et porte son propre identifiant ; un envoi répété n'ajoute rien.

## 5. Évaluation des ouvrières
- Calculée par le code, jamais par le modèle.
- J1 à J14 : intégration ; J15 à J30 : test ; première évaluation à J30, sur la ponctualité et les défauts de J15 à J30. Rendement affiché pour information tant que les temps standard ne sont pas fixés (phase de 45 jours), évalué ensuite.
- Pénalisant : retards répétés, défauts critiques et majeurs au-delà du seuil. Non pénalisant : défauts mineurs (affichés), accident, faute du dossier technique, consigne tracée imprécise, retard ou absence justifié.
- Vol et dommage volontaire : hors système ; seul le fait matériel est enregistré.
- Horaires par jour de semaine et tolérance, réglables. Seuils saisis à l'écran (fictifs et signalés comme tels en démo) ; sans seuil, chiffres affichés et personne n'est déclarée au-delà.
- Correction : motif obligatoire, note calculée toujours visible. Remise orale ; la suite relève d'un entretien, jamais du système.
- Aucun salaire ; heures sans montant.

## 6. Données et échanges
- Démo : données fictives uniquement. Avant usage réel : autorisation INPDP et avis juridique.
- Chaque décision de l'agent est tracée et rejouable.
- Deux échanges avec la boutique (ADR 0018) : vérifier une référence, entrée de stock idempotente. Contrat unique dans le dépôt de la boutique ; copie dans `docs/annexes/`.
- Aucun texte d'interface en dur (ADR 0014) : français, arabe après la démo.

## 7. Essais et eval
- Mode démo seulement : générateur d'un mois de données et date simulée.
- Eval en Python, hors CI : cas YAML (situation, attendu, interdits), notée par code, 3 répétitions pour les règles interdites, rapport Markdown (réussites, échecs, coût, comparaison). Une règle interdite violée = refus.
- Écran d'édition des règles avec bouton « Tester » ; activation seulement si l'eval passe et que la propriétaire accepte.
- Comparaison de modèles : après la démo, mêmes cas, résultat indicatif.

## 8. Ordre de construction
1. **Parcours simple :** ordre → pointage → plan validé → début et fin de lot → fin d'ordre → stock.
2. Absence, imprévus et sorties en cours de journée.
3. Eval des consignes.
4. Défauts avec leurs classes, seuils, retouche, évaluation J30, données générées.
5. Pause sur consigne et première pièce bloquante (abandonnées pour la démo si le temps manque).

S'il reste du temps : correction après coupe, documents imprimables, tableau de bord.
Après la démo : QR et lecteur, nettoyage, métrage et retrait, heures supplémentaires, arabe, mode sans boutique, comparaison de modèles.

## 9. Critères de fin des étapes
Détaillés par tâche dans `docs/planification.md`. Pour chaque étape : critères d'acceptation vérifiés, `pytest` et `ruff` verts, aucun appel au vrai modèle dans les tests, docs à jour.
