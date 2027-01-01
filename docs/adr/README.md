# Décisions d'architecture (ADR)

Format : Statut · Date · Contexte · Décision · Alternatives rejetées · Conséquences. Statuts : Proposé, Accepté, Remplacé par XXXX.
Numérotation continue. Un ADR accepté ne se modifie pas : on le remplace par un nouvel ADR. Un ADR « Proposé » est accepté quand sa pull request est fusionnée.

| N° | Titre | Statut |
|---|---|---|
| 0001 | Backend Python, FastAPI et Pydantic | Accepté |
| 0002 | Base SQLite puis PostgreSQL, SQLAlchemy 2 et Alembic | Remplacé par 0048 |
| 0003 | Agents : SDK Anthropic direct, droits limités | Remplacé par 0013 |
| 0004 | Interface atelier Jinja et HTMX, tableau de bord Streamlit | Remplacé par 0014 |
| 0005 | PDF avec ReportLab, QR avec qrcode, identifiants opaques | Remplacé par 0015 |
| 0006 | Machine à états par lot et journal d'événements en ajout seul | Remplacé par 0016 |
| 0007 | Hébergement cloud, région à choisir en phase 0b | Remplacé par 0017 |
| 0008 | Intégration boutique par le contrat 0.2.1 et un serveur factice | Remplacé par 0018 |
| 0009 | Phase 0a avec données fictives, phase 0b avec valeurs mesurées | Accepté |
| 0010 | Le projet sert aussi de support à la certification Claude Certified Architect | Accepté (suspension du code remplacée par 0012) |
| 0011 | Intégration continue avec GitHub Actions | Accepté |
| 0012 | Reprise du code avant la démo et mode de travail par étape | Accepté |
| 0013 | Un seul agent qui construit le plan, vérifié par le code, validé par la propriétaire | Accepté ; partiellement remplacé par 0024, 0038, 0056, 0063 et 0065 |
| 0014 | Interfaces Jinja et HTMX seulement, textes traduisibles | Accepté |
| 0015 | Pointage par code tapé, sans QR ni coupons avant la démo | Accepté |
| 0016 | États d'ordre et de carte de travail, journal en ajout seul | Accepté ; partiellement remplacé par 0024 et 0067 |
| 0017 | Démo locale avec Docker Compose, cloud après la démo | Accepté |
| 0018 | Deux échanges avec la boutique derrière une interface | Accepté ; partiellement remplacé par 0064 |
| 0019 | Départ avec un lot en cours, le lot passe en pause | Accepté |
| 0020 | Heures stockées en UTC, affichées dans le fuseau de l'atelier | Accepté |
| 0021 | Reprise d'un lot en pause par une autre ouvrière, sortie en cours de journée | Accepté ; plan après 30 minutes fait par le code (0038) |
| 0022 | Imprévus en texte libre envoyés au modèle, prénoms refusés avant l'envoi | Accepté ; partiellement remplacé par 0062 |
| 0023 | Correction des pointages par ajout ou annulation, jamais par modification | Accepté ; partiellement remplacé par 0039 |
| 0024 | Périmètre de la démo : pas d'évaluation individuelle, règles fixes, boutique suspendue | Accepté |
| 0025 | Chat avec l'agent comme accueil, formulaires en mode secours | Accepté ; partiellement remplacé par 0038 |
| 0026 | Un blocage déclaré par la propriétaire retient les cartes dans le plan | Accepté ; partiellement remplacé par 0038 et 0056 |
| 0027 | Interface chaleureuse, pages du serveur et htmx | Accepté ; couleurs remplacées par 0032 |
| 0028 | Pièces abîmées notées avant l'envoi | Accepté |
| 0029 | La retouche est une carte du plan, l'ordre peut être partiellement livré | Accepté |
| 0030 | Le mode démo joue une semaine fictive et simule la date | Accepté ; partiellement remplacé par 0049 et 0052 |
| 0031 | Une démarche guidée « Préparer ma journée », en plus du chat | Remplacé par 0066 |
| 0032 | Style clair et violet (remplace les couleurs de l'ADR 0027) | Accepté |
| 0033 | L'atelier retrouve la clé de l'agent dans le compte Windows | Accepté |
| 0034 | Rôles et gardes de routes (version allégée avant la démo) | Accepté ; durée de session remplacée par 0040, point 7 par 0052 |
| 0035 | L'agent apprend des écarts entre plan proposé et plan validé, par PR seulement | Remplacé par 0053 |
| 0036 | L'agent propose une règle et un cas d'eval, la PR et l'eval décident | Remplacé par 0053 |
| 0037 | Les règles vivent dans un fichier du dépôt ; adoption avec une eval réelle acceptée | Accepté ; partiellement remplacé par 0053 |
| 0038 | Le code construit le plan, l'agent traduit le texte libre | Accepté |
| 0039 | L'agent propose un lot de changements, simulé puis appliqué après validation | Accepté ; partiellement remplacé par 0067 |
| 0040 | Session de la propriétaire close après 15 minutes sans action | Accepté |
| 0041 | L'agent propose des critères que le planificateur connaît, le code écrit la règle | Remplacé par 0053 |
| 0042 | Écrans épurés, travail choisi par la propriétaire, lots laissés en attente | Accepté ; partiellement remplacé par 0058 |
| 0043 | Table des machines, une panne arrête un travail si aucune autre machine ne le fait | Accepté ; partiellement remplacé par 0056 |
| 0044 | Le mode démo se choisit à l'écran, avec deux bases séparées | Remplacé par 0049 |
| 0045 | Pas d'écran Soucis, un souci se note là où il se trouve ou se dit à l'assistant | Accepté |
| 0046 | La démo lancée par Docker se quitte à l'écran | Remplacé par 0049 |
| 0047 | Personne n'attend tant qu'un travail est prêt | Accepté |
| 0048 | PostgreSQL dès maintenant, dans un volume Docker | Accepté ; partiellement remplacé par 0052 et 0054 |
| 0049 | Une seule base, remplie avec des données de départ | Accepté ; partiellement remplacé par 0052 |
| 0050 | Refuser un plan dit ce qui ne va pas, et le code en tient compte | Accepté |
| 0051 | La propriétaire crée son mot de passe à l'écran, à la première connexion | Accepté |
| 0052 | Une seule version de l'atelier, sans plan B | Accepté ; partiellement remplacé par 0054 |
| 0053 | Pas d'auto-apprentissage, les règles se changent à la main | Accepté |
| 0054 | PostgreSQL est le seul moteur de base | Accepté |
| 0055 | Le motif d'un refus se dit aussi à l'assistant | Accepté |
| 0056 | Une ouvrière placée sur une machine, « Sans tâche » quand la machine tombe en panne | Accepté ; partiellement remplacé par 0060 |
| 0057 | L'atelier d'essai sur internet, avec Render et Neon | Accepté |
| 0058 | Tous les écrans dans le menu, sans page « Plus » | Accepté |
| 0059 | Tests en parallèle sur GitHub, courts quand le code ne change pas | Accepté |
| 0060 | Le plan partage les machines, en partant des habitudes | Accepté |
| 0061 | Le temps prévu de chaque ouvrière est montré à la propriétaire | Accepté |
| 0062 | Les prénoms remplacent les codes, à l'écran et chez l'assistant | Accepté ; partiellement remplacé par 0063 |
| 0063 | Le métier ne connaît pas le fournisseur du modèle, et une API gratuite prend le relais de Claude | Accepté ; partiellement remplacé par 0065 |
| 0064 | Un article n'a pas besoin d'exister dans la boutique | Accepté |
| 0065 | La propriétaire choisit le modèle de l'assistant dans « Paramètres » | Accepté ; partiellement remplacé par 0072 |
| 0066 | Plus de démarche guidée, une seule adresse par écran | Accepté |
| 0067 | Une commande lancée se corrige, se suspend ou s'annule | Accepté |
| 0068 | Une ouvrière se corrige, se retire et se reprend ; un article et une opération se renomment | Proposé |
| 0069 | Les modèles gratuits de NVIDIA s'ajoutent aux secours | Accepté |
| 0070 | Un lot commencé compte pour ce qui reste, et se signale le lendemain | Accepté |
| 0071 | La nuit d'un départ oublié n'entre pas dans le temps mesuré | Proposé |
| 0072 | Les modèles de secours se voient dans « Paramètres », même sans clé | Proposé |
