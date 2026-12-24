# SPEC : agent de pilotage d'un atelier de confection

Version du 2026-12-23 (périmètre de la démo, ADR 0024 ; chat avec l'agent, ADR 0025 ; plan construit par le code, ADR 0038 et 0039). Décisions d'architecture : `docs/adr/`. Priorités : `docs/FEUILLE-DE-ROUTE.md`. Tâches : `docs/planification.md`.

## 1. Objet et périmètre
- **Cliente cible :** la propriétaire d'un atelier de confection de 12 personnes au maximum. Le premier atelier est un prototype : rien de propre à un atelier n'est écrit en dur.
- **Objectif :** personne n'a à réfléchir à quoi faire maintenant. Le code propose le plan, la propriétaire décide.
- **Entrée :** un ordre de fabrication saisi par formulaire ou décrit dans le chat. **Sortie :** des pièces entrées en stock dans la boutique (connecteur facultatif).
- **Hors périmètre :** conception, patronnage, achats, coûts, prix, salaires.
- **Démo :** 15 janvier 2027, sur un poste local (ADR 0017).

## 2. Rôles
- **Propriétaire** (propriétaire-responsable) : saisit les ordres et les dossiers techniques, par formulaire ou en les décrivant à l'agent, confirme, valide les plans, contrôle, corrige, règle les paramètres.
- **Ouvrières** : tapent leur code pour pointer et pour débuter ou finir un lot.
- **Connexion (ADR 0034)** : la propriétaire se connecte par mot de passe (un seul compte) ; tous ses écrans et le chat sont refusés sans session. Le pointage et le grand écran restent ouverts, sans connexion. En mode démo seulement, `ATELIER_AUTH=desactivee` coupe la connexion (plan B, bandeau sur chaque écran).
- **Première connexion (ADR 0051)** : sans mot de passe, la propriétaire le crée à l'écran, sur le poste de l'atelier, une seule fois ; elle est ensuite connectée.
- **Fin de session (ADR 0040)** : après 15 minutes sans action, au plus tard 8 heures après la connexion ; un pointage ne la ferme pas et ne la prolonge pas.
- Aucun nom en dur. L'agent ne reçoit que des codes d'ouvrières.

## 3. Agent
Un seul agent (ADR 0013), SDK Anthropic direct, Sonnet 5.5 configurable à version fixée. Il traduit une demande en texte libre en appels aux fonctions du code, puis présente le résultat ; il ne construit pas le plan (ADR 0038). Il demande ce qui manque, sans inventer. Invariants : voir `CLAUDE.md`.

### Chat et mode secours (ADR 0025, modifié par 0038 et 0039)
- Un seul chat, le même sur tous les écrans de la propriétaire : la conversation continue quand elle change d'écran. Absent du pointage et du grand écran.
- L'accueil est ce chat en pleine page. L'agent connaît l'écran ouvert ; il choisit la fonction du code à appeler ; les calculs et les contrôles restent en code.
- Lecture : réponse immédiate. Modification : l'agent prépare, le code vérifie, la propriétaire confirme sur une carte, le code enregistre. Rien n'est enregistré sans confirmation.
- Une demande qui porte plusieurs faits donne un seul lot : faits compris, nouveau plan, effets de bord. Simulé, validé ou refusé en bloc, annulable ; recalculé si l'atelier a changé entre-temps (ADR 0039).
- Les formulaires font la même chose sans agent ; ils ne sont plus réservés aux pannes.
- Mode secours : si l'agent est en panne (pas de connexion, clé absente ou refusée, crédit épuisé, service saturé), un bandeau en donne la cause et les formulaires s'affichent, avec un bouton « Réessayer l'agent ».
- Toujours hors du chat : pointage des ouvrières (par code), correction d'une heure passée (interdite à l'agent, qui peut seulement proposer un départ ou une arrivée à l'heure actuelle), prénoms (création d'une ouvrière par formulaire).

## 4. Parcours
### Ordre et dossier technique
- Contenu, par formulaire ou par le chat : quantité par variante, échéance, opérations, urgence éventuelle. Chaque référence (SKU) est vérifiée auprès de la boutique. Une échéance déjà passée est refusée, au formulaire comme au chat.
- Dossier technique saisi une fois par article (fiche) : liste ordonnée d'opérations choisies dans une liste gérée par la propriétaire, consigne libre, PDF facultatif, temps estimé par pièce pour chaque opération.
- Chaque ordre reçoit une copie modifiable de la fiche, figée au lancement : modifier la fiche ne change pas les ordres en cours.

### Coupe et lots
- La coupe est une carte du plan ; à la fin, la propriétaire saisit la quantité réellement coupée. Réception, repos, rétraction, matelas et contrôle des pièces coupées : non suivis.
- Le code crée les lots (taille par défaut réglable) ; la propriétaire ajuste. Total par étape = quantité coupée.
- Chaque lot sur une opération est une carte de travail suivie.
- Première pièce bloquante : une fois par opération et par commande, la propriétaire la valide ; les autres lots de cette opération attendent, les ouvrières reçoivent d'autres tâches. Hors démo : après la démo (ADR 0024).

### Plan
Construit par le code (ADR 0038), sans agent ni clé API :
- Règles lues dans `regles.txt` ; une ligne que le code ne connaît pas est une erreur affichée.
- Vérifications du code, validation avec ce qui change, ancien plan suivi tant que le nouveau n'est pas validé, affectation modifiable à la main.
- À tout moment, la propriétaire peut choisir une commande urgente dans la liste ou en ajouter une, corriger la présence d'une ouvrière et relancer la planification.
- Délai impossible : alerte visible sur le plan, l'ordre des priorités ne change pas. Sans horaires de travail connus, elle ne signale que les retards certains.
- Refuser un plan demande ce qui ne va pas (commande à passer d'abord, ouvrière trop chargée, lot qui change trop de mains) ; le code refait un plan qui en tient compte, ou dit pourquoi il ne change pas. Rien ne change dans les règles (ADR 0050).
- Règle facultative « même ouvrière pour tout le lot » : connue du code, non activée (ADR 0041).
- Un imprévu se note par formulaire ou se dit à l'assistant ; il n'y a pas d'écran Soucis (ADR 0045).

### Suivi
- Chaque ouvrière tape son code : arrivée, début et fin de lot, départ (ADR 0015).
- Durée réelle à la place de l'estimation après 5 lots de la même opération (réglable), en médiane ; l'estimation reste visible.
- Tableau « À faire » : ce qui attend une décision, ce qui est en cours, ce qui est fini aujourd'hui. Rangé par le code, jamais par ouvrière.
- **Lots par commande** (décision du 23 décembre 2026, fait) : la propriétaire peut à tout moment voir les lots dans une liste de tâches. La commande regroupe ses lots, comme un « epic » regroupe ses tickets dans Jira : on voit l'avancement de la commande, puis chaque lot et son état (à faire, en cours, bloqué, terminé). L'état vient des pointages, rien n'est déplacé à la main, et aucune ouvrière n'est nommée.
- Grand écran : prénom, lot en cours, lot suivant. Jamais de motif, de retard ni de note.
- Imprévus en texte libre : dits à l'assistant, qui propose un lot de changements avec son plan (ADR 0039 et 0045). Rappel à l'écran de ne pas écrire de nom.
- Sortie en cours de journée : code à la sortie et au retour ; durée seule, jamais le motif ; temps déduit du lot en cours. Le lot peut être repris par une autre. Un nouveau plan est proposé après 30 minutes sans retour (réglable) ; bouton « replanifier » disponible avant.
- La propriétaire corrige les pointages (tracé, motif).
- Consigne fausse : bouton « pause » sur l'opération, correction tracée, replanification. Hors démo : après la démo (ADR 0024).

### Défauts, retouche et stock
- Démo : un seul type de défaut, sans classe ni seuil (ADR 0024). Au contrôle : type, puis « retouche » ou « rebut ».
- Retouche : carte du plan avec temps estimé ; à la fin « vendable » ou « rebut ».
- Pièces conformes envoyées tout de suite ; retouchées envoyées ensuite si vendables ; ordre « partiellement livré » entre-temps.
- Plus de pièces coupées que commandées : à l'envoi, la propriétaire choisit la commande seule ou tout ; le surplus reste à l'atelier.
- Pièces abîmées notées par erreur : « Annuler la dernière saisie », tant que la retouche n'est pas créée ; tracé.
- Chaque envoi est validé par la propriétaire et porte son propre identifiant ; un envoi répété n'ajoute rien.

## 5. Ambiance et blocages (ADR 0024)
- Principe : l'ambiance de l'atelier doit être douce et efficace.
- Deux critères pour chaque écran, dans cet ordre : une personne peu habituée à l'informatique s'en sort seule ; la propriétaire, femme de terrain, comprend au premier regard et finit en peu d'étapes. Une question par écran ; un état ne ressemble jamais à un bouton, un bouton dit son action. Les lots se retrouvent toujours au même endroit, rangés sous leur commande.
- Interface chaleureuse (ADR 0027, couleurs de l'ADR 0032) : prénom d'abord, mots de tous les jours, avancement de la commande et jamais par ouvrière, blocage montré par sa cause.
- Aucune évaluation individuelle : ni à 30 jours, ni note, ni classement, ni rendement, ni seuil, ni horaire ou tolérance.
- L'écran montre les blocages et leur cause (absence, machine, matière, consigne, etc.). Les machines sont notées avec leur opération ; une panne arrête l'opération seulement si aucune autre machine ne la fait (ADR 0043). Affiché à la propriétaire seulement, pas au grand écran.
- Même temps estimé pour toutes les ouvrières ; médiane après 5 lots d'une opération (§4).
- Calculé par le code, jamais par le modèle.
- Vol et dommage volontaire : hors système ; seul le fait matériel est enregistré.
- Aucun salaire ; heures sans montant.

## 6. Données et échanges
- Démo : données fictives uniquement. Avant usage réel : autorisation INPDP et avis juridique.
- Chaque décision de l'agent est tracée et rejouable.
- Une page Envois réunit les envois de tous les ordres ; mêmes contrôles que l'écran de l'ordre.
- Deux échanges avec la boutique (ADR 0018) : vérifier une référence, entrée de stock idempotente. Contrat unique dans le dépôt de la boutique ; copie dans `docs/annexes/`.
- Boutique suspendue jusqu'à la démo, pas arrêtée (ADR 0024) : ce qui est fusionné est gardé ; la démo tourne sans elle (adaptateur en mémoire ou serveur factice).
- Base PostgreSQL, dans un volume persistant (ADR 0048). Une seule base, remplie au départ de données fictives (ADR 0049).
- Aucun texte d'interface en dur (ADR 0014) : français, arabe après la démo.

## 7. Essais et eval
- Générateur d'une semaine de données de départ. Mode démo : seulement l'affichage du compteur de l'assistant. Date simulée : plan B seulement.
- **Simulation en ligne** : une page publique, sans connexion ni agent, où l'on change l'équipe, les commandes et les machines, puis on replanifie. Même planificateur, recopié en JavaScript et comparé au code par un test. Ni documentation ni vitrine.
- Eval en Python, hors CI : cas YAML (situation, attendu, interdits), notée par code, 3 répétitions pour les règles interdites, rapport Markdown (réussites, échecs, coût, comparaison). Une règle interdite violée = refus.
- Règles modifiées dans le dépôt, sans écran d'édition ni bouton « Tester » (ADR 0024). Toute modification d'une règle ou d'une consigne passe le script d'eval avant fusion.
- Comparaison de modèles : après la démo, mêmes cas, résultat indicatif.

### Auto-apprentissage (ADR 0035 à 0037, 0041)
- Le code compare chaque semaine le plan proposé et le plan validé, sans jamais nommer une ouvrière.
- L'agent peut en tirer une règle, choisie parmi les critères que le planificateur connaît, et un cas d'eval. Le code vérifie qu'elle améliore les plans.
- Rien ne change seul : une règle n'entre en service que par une PR, avec une eval réelle acceptée.

## 8. Ordre de construction
Priorités et état : `docs/FEUILLE-DE-ROUTE.md`. Les numéros d'étape ne donnent pas l'ordre.
- Étapes 1 à 4, faites : parcours simple ; absence, imprévus et sorties ; eval et chat ; défauts, retouche, blocages et semaine de démo.
- Étape 6 : connexion de la propriétaire, version allégée. Reste la répétition dans Docker.
- **Étape 7, en cours :** planification autonome, par le code et les formulaires, puis agent pour le texte libre.
- Étape 6 bis, après la démo : reste de la sécurité, obligatoire avant tout hébergement.
- Étape 5, après la démo : pause sur consigne, première pièce bloquante.

Après la démo aussi : correction après coupe, documents imprimables, tableau de bord, classes et seuils de défauts, écran d'édition des règles avec « Tester », QR et lecteur, nettoyage, métrage et retrait, heures supplémentaires, arabe, mode sans boutique, comparaison de modèles (ADR 0024).

## 9. Critères de fin des étapes
Détaillés par tâche dans `docs/planification.md`. Pour chaque étape : critères d'acceptation vérifiés, `pytest` et `ruff` verts, aucun appel au vrai modèle dans les tests, docs à jour.
