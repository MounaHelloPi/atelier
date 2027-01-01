# Planification : étapes ouvertes

Critères d'acceptation des tâches ouvertes. **L'ordre des priorités est dans `docs/FEUILLE-DE-ROUTE.md`**, nulle part ailleurs. Détail des tâches terminées : `docs/archive/planification-etapes-1-a-4-et-6.md`.

Légende : ☐ à faire · ◐ en cours · ☑ terminé · ⊘ hors démo (ADR 0024). Une étape à la fois ; un plan validé par étape, puis les tâches s'enchaînent (ADR 0012).
Une tâche n'est terminée que si ses critères d'acceptation sont vérifiés et que `pytest` et `ruff` sont verts.

**Démo : 15 janvier 2027.** Périmètre : ADR 0024, puis ADR 0038 et 0039.

## Étapes terminées
- ☑ Étape 1, parcours simple (12 décembre 2026).
- ☑ Étape 2, absence, imprévus, sorties.
- ☑ Étape 3, eval et chat, sauf l'essai de la 3.10 ci-dessous.
- ☑ Étape 4, défauts, blocages, mode démo, navigation.

## Reste de l'étape 3
- ◐ **3.10 Essai par une personne qui ne connaît pas l'outil** (avant la démo). La démarche guidée « Préparer ma journée » (ADR 0031) est remplacée depuis le 25 décembre 2026 par l'accueil et le menu (ADR 0066, tâche 8.32). *Critères :* depuis une base sans article ni commande, elle arrive seule de l'accueil à un plan validé, puis au pointage ; l'accueil indique la prochaine étape ; un message d'erreur dit quoi faire ; marche sans JavaScript et sans agent. *Reste :* l'essai lui-même (`docs/A-FAIRE.md`).

## Reste de l'étape 6 : rôles et gardes de routes, version allégée (ADR 0034)
Tâches 6.1 à 6.3 terminées. L'étape 6 bis, après la démo, est plus bas.
- ☑ **6.4 Mode démo, documentation et essai.** Répétition connectée dans Docker réussie le 25 décembre 2026 (porteuse du projet). (`docs/CHOIX.md` §36.) Le réglage qui coupait la connexion et le plan B sont supprimés (tâche 6.7). *Critères :* aucun port publié hors de `127.0.0.1` (test) ; parcours de démo rejoué de bout en bout, connecté, dans Docker ; une ouvrière au poste n'atteint aucun écran de la propriétaire ; grand écran affiché sans connexion.
- ☑ **6.5 Session close après inactivité (ADR 0040).** Demande de la porteuse du projet (22 décembre 2026). *Critères :* 15 minutes sans action ferment la session, 8 heures au plus ; un écran qui se recharge seul ne la prolonge pas ; un pointage ne la ferme pas et ne la prolonge pas ; session close, aucun écran de la propriétaire ne s'ouvre ; un envoi refusé ramène à la page du formulaire après connexion. *Fait :* code et tests, PR 111 fusionnée le 22 décembre 2026. Répétition Docker réussie le 25 décembre 2026.
- ☑ **6.6 Premier mot de passe à l'écran (ADR 0051).** Demande de la porteuse du projet (24 décembre 2026). *Critères :* sans mot de passe, toute page mène à la création, sans commande affichée ; mot de passe tapé deux fois, puis accueil ouvert ; jamais proposée ni acceptée une seconde fois, même après un double clic ; refusée hors du poste de l'atelier ; commande gardée en secours. *Fait :* code et tests ; parcours vu dans Docker sous Linux, avec PostgreSQL. Première connexion, connexion et déconnexion essayées sous Windows par la porteuse du projet.
- ◐ **6.7 Une seule version, sans plan B (ADR 0052).** Demande de la porteuse du projet (24 décembre 2026). *Critères :* un seul fichier compose ; aucun réglage ne coupe la connexion ni ne change la date, même resté dans un ancien `.env` ; plus aucun guide ne propose le plan B. *Fait :* code, tests et guides. *Reste :* `demarrer.ps1` à relancer sous Windows.
- ◐ **6.8 PostgreSQL seul, sans logique de démo (ADR 0054).** Demande de la porteuse du projet (24 décembre 2026). *Critères :* aucune autre base acceptée ; tests et eval sur PostgreSQL ; une commande hors de Docker agit sur la base de l'atelier ; seul le compteur de l'assistant change pendant la démo. *Fait :* code, tests et guides. *Reste :* tests et eval à lancer sous Windows.

## Étape 7 : planification autonome (ADR 0038 et 0039)
Plan validé par la porteuse du projet le 22 décembre 2026, à démontrer le 15 janvier 2027. Ordre : 7.1 → 7.6, une PR chacune. La répétition Docker (6.4) se fait après la 7.5, pour ne pas la refaire.
- ☑ **7.1 Spécifications.** ADR 0038 et 0039, SPEC, `CLAUDE.md`, glossaire. *Critères :* les textes disent la même chose.
- ☑ **7.2 Planificateur en code.** `planning/planner.py` à la place de `demo.propose()`, règles lues dans `regles.txt`, alerte de délai impossible. *Critères :* les 9 cas de plan de l'eval réussis en test ordinaire ; 0 plan refusé et 0 carte urgente derrière une carte ordinaire sur des ateliers tirés au hasard ; ligne de règle inconnue, en double ou manquante = erreur.
- ☑ **7.3 Replanifier sans agent.** Bouton, sortie de 30 minutes et demande de plan du chat. *Critères :* tout marche sans clé API ; décision tracée et rejouable ; plan lié à un imprévu encore demandé à l'agent.
- ☑ **7.4 Formulaires.** Commande urgente choisie dans la liste ou ajoutée, présence corrigée en un clic. *Critères :* urgence, absence et nouveau plan sans ouvrir le chat ; correction tracée (ADR 0023).
- ☑ **7.5 Agent.** Outils « proposer », lot simulé, validation, annulation, proposition périmée recalculée, faits récents transmis. *Critères :* aucune écriture avant validation ; exemple de la brodeuse partie avec une commande urgente joué de bout en bout ; eval réelle acceptée avant fusion (crédit API). *Fait :* code et tests ; eval réelle acceptée le 24 décembre, 31 cas sur 31 (`docs/eval/lot-agent.md`).
- ☑ **7.6 Démo.** Article de la démo en plusieurs couleurs et tailles (pantalon large), imprévus de l'écran Soucis encore planifiés par l'agent (à trancher), `docs/demo.md` et mesure des tokens. *Critères :* démo rejouée. *Fait :* article et déroulé de la démo (étapes 1 à 9 rejouées sur les nouveaux écrans, agent simulé). Tokens mesurés le 24 décembre 2026 (`docs/eval/comparaison-2026-12-24-1222.md`). Répétition réussie le 25 décembre 2026. *Apprentissage :* retiré (ADR 0053).

## Étape 8 : écrans épurés (ADR 0042)
Maquette validée par la porteuse du projet le 23 décembre 2026. Ordre : 8.1 → 8.6, une PR chacune, empilées.
- ☑ **8.1 Accueil et menu court.** *Critères :* cinq entrées de menu ; chaque écran retiré du menu est sous « Plus » ; un seul bouton plein à l'accueil ; trois décisions au plus, puis un lien vers toutes.
- ☑ **8.2 À faire.** *Critères :* les lots rangés sous leur commande, leur étape visible ; aucune ouvrière nommée.
- ☑ **8.3 Nouvelle commande et lots.** *Critères :* trois questions, une par écran ; lots montrés avant d'être créés ; contrôles inchangés.
- ☑ **8.4 Choix du travail.** *Critères :* commande entière ou lots, dans l'ordre voulu ; choix respecté par tous les plans du code ; sans choix, plan inchangé.
- ☑ **8.5 Plan du jour.** *Critères :* colonne « Sans ouvrière » ; glisser à la souris et clic ; lot remis en attente accepté, carte oubliée toujours refusée ; tout marche sans JavaScript.
- ☑ **8.6 Assistant à droite.** *Critères :* ouvert et fermé depuis chaque écran ; formulaire en cours de saisie gardé.
Suite, maquette validée par la porteuse du projet le même jour (écrans sous « Plus ») :
- ☑ **8.7 « Plus » et ouvrières.** *Critères :* chaque tuile dit l'état de son écran ; présence et savoir-faire au même endroit ; plan dépassé signalé, avec un bouton pour le revoir.
- ☑ **8.8 Machines** (ADR 0043). *Critères :* nom, opération, en marche ou en panne ; une panne arrête l'opération seulement si aucune autre machine ne la fait ; sans machine notée, rien ne change.
- ☑ **8.9 Pas d'écran Soucis** (ADR 0045, décision du 24 décembre 2026). *Critères :* une matière ou une consigne qui manque se note et se lève dans « À faire », sans numéro de carte ; un travail arrêté par l'assistant se lève sans lui ; plus aucun lien vers Soucis ni Imprévus.
- ☑ **8.10 Articles et envois.** *Critères :* fiche lisible d'un coup d'œil ; envoi et pièces abîmées sur la même ligne ; contrôles inchangés.
- ☑ **8.11 Grand écran et pointage.** *Critères :* lisible de loin ; code au pavé tactile ; aucune cause de blocage au mur.
- ☑ **8.12 Paramètres et mode démo** (ADR 0044). Remplacé le 24 décembre 2026 : une seule base, remplie de données de départ (ADR 0049).
- ☑ **8.15 Retours après essai.** *Critères :* la démo se quitte à l'écran quelle que soit la commande Docker habituelle ; même image à l'accueil d'un atelier vide ; « Plus » sans page déjà atteinte par le menu ; plus d'étape Soucis dans la simulation.
- ☑ **8.16 Nouvel article guidé.** *Critères :* aucune liste vide dans un atelier neuf ; le nom, puis les minutes par travail ; le même écran depuis « Articles » et « Nouvelle commande ».
- ☑ **8.14 Consigne de l'assistant sans l'écran Soucis.** *Critères :* aucun écran absent n'est cité ; eval réelle acceptée avant la fusion. À joindre, pour ne payer qu'une eval : le motif d'un refus dit en texte libre (« pas trop pour B2 »), traduit dans les demandes de l'ADR 0050. *Fait :* code, tests et quatre cas d'eval (ADR 0055) ; eval réelle acceptée le 25 décembre 2026.
- ☑ **8.17 Refuser un plan utilement** (ADR 0050). *Critères :* un motif donne un plan qui le suit ; un plan identique au plan refusé est annoncé, avec la raison ; aucune règle activée ; tout marche sans agent.
- ☑ **8.13 Compteur de l'assistant.** *Critères :* tokens, taille du contexte et outils appelés, en direct.
- ☑ **8.18 Couleur et taille dans une liste, message juste, mots simples.** *Critères :* aucune référence à écrire pour un article déjà fabriqué ; « la journée est prête » seulement s'il ne reste ni travail sans ouvrière ni décision ; plus de « SKU », « ordre » ni « brouillon » dans les textes que l'assistant ne lit pas.
Demande de la porteuse du projet (25 décembre 2026, ADR 0056), plan validé le même jour, une PR chacune, empilées :
- ☑ **8.19 Ouvrière sur une machine, et panne.** *Critères :* une ouvrière par machine et l'inverse, seulement si elle sait faire ce travail ; panne : « Sans tâche » à l'écran de la propriétaire, lots rendus à « À faire », même celui en cours, temps gardé ; rien au grand écran ; tout par formulaire.
- ☑ **8.20 Le plan suit les machines.** *Critères :* une ouvrière placée ne reçoit que le travail de sa machine ; ce travail ne va qu'à celles qui y sont placées ; personne de placé, plan inchangé ; vérificateur d'accord.
- ☑ **8.21 L'assistant et les machines.** Eval réelle acceptée le 25 décembre 2026. *Critères :* placer, noter une panne ou une remise en marche en une carte, annulable ; codes seulement ; eval réelle acceptée avant la fusion, avec celle de la 8.14.
- ☑ **8.22 Réponse de l'assistant au fil de l'eau** (demande du 25 décembre 2026). *Critères :* le texte s'affiche pendant que le modèle l'écrit, écran et panneau ; compteur, outils et cartes inchangés ; une coupure garde le message.
- ☑ **8.23 Tous les écrans dans le menu** (ADR 0058, demande du 25 décembre 2026). *Critères :* ni page ni entrée « Plus » ; chaque écran à un clic sur ordinateur ; « Planifier » et « Plan du jour » séparés ; même liste sur téléphone.
- ☑ **8.24 Le plan partage les machines** (ADR 0060, demande du 25 décembre 2026, remplace la règle de la 8.20). *Critères :* l'habitude de l'écran « Machines » est la valeur par défaut ; une machine à une seule ouvrière par plan ; une assembleuse sans machine prend celle de `C01`, qui fait une finition ; la machine du jour se voit et se change sur le plan sans toucher à l'habitude ; une panne ne retire que le travail de cette machine.
- ☑ **8.25 Temps prévu par ouvrière** (ADR 0061, demande du 25 décembre 2026). *Critères :* temps estimé sur chaque lot, total par ouvrière, « Plus d'une journée » au-delà de 7 h 30 ; pour la propriétaire seule.
- ☑ **8.26 Prénoms à la place des codes** (ADR 0062, demande du 25 décembre 2026). Eval réelle acceptée le 25 décembre 2026. *Critères :* aucun code hors « Ouvrières » et du pointage ; un message avec un prénom part à l'assistant ; un prénom inconnu ou en double n'est pas deviné.
- ☑ **8.27 Coût estimé de l'assistant** (demande du 25 décembre 2026). *Critères :* en dollars, pour la dernière demande, depuis ce matin et pour chaque demande de l'historique ; selon le modèle et le cache ; un tarif inconnu est dit, jamais 0 ; masqué avec le mode démo.
- ◐ **8.28 Fournisseur isolé et API gratuites de secours** (ADR 0063, demande du 25 décembre 2026). Codé ; reste l'eval réelle du modèle de secours. *Critères :* ni `planning` ni `chat` n'importent un fournisseur ; la demande à Claude ne change pas ; sans clé de secours, rien ne change ; Claude en panne ou sans crédit, le secours répond avec les mêmes outils et contrôles ; le modèle qui a répondu est au journal et au compteur.
- ☑ **8.29 « Commandes » dans le menu** (demande du 25 décembre 2026). *Critères :* la liste et « Nouvelle commande » à un clic du menu ; plus de saisie de commande sous `/journee` ; les anciennes adresses redirigent.
- ☑ **8.30 Article inconnu de la boutique** (ADR 0064, demande du 25 décembre 2026). *Critères :* un nouvel article se commande sans référence à écrire ; une référence mal écrite est encore refusée ; à l'envoi, les pièces inconnues attendent sans bloquer les autres, ou sont gardées à l'atelier et la commande se termine.
- ☑ **8.31 Choisir le modèle de l'assistant** (ADR 0065, demande du 25 décembre 2026). *Critères :* « Paramètres » montre seulement les modèles dont la clé est donnée, avec leur prix et s'ils sont vérifiés ; un clic, effet dès la demande suivante ; les autres prennent le relais ; sans choix, rien ne change ; choix tracé au journal.
- ☑ **8.32 Routes obsolètes et démarche guidée retirées** (ADR 0066, demande du 25 décembre 2026). *Critères :* une seule adresse par écran ; d'un atelier vide au plan validé sans la démarche ; les anciennes pages redirigent ; l'alerte « personne ne connaît ce travail » est gardée ; l'assistant connaît tous les écrans du menu.
- ☑ **8.33 Corriger, suspendre ou annuler une commande** (ADR 0067, demande du 26 décembre 2026). *Critères :* tout se fait depuis la page de la commande, sans agent ; une taille dont la coupe a commencé ne change plus ; suspendue, l'opération en cours se termine et la reprise rend le même plan ; annulée, plus aucun de ses lots n'est au plan, au grand écran ni au pointage, et ses pièces finies sont notées gardées à l'atelier.
- ☑ **8.34 Défauts et messages des formulaires** (test des formulaires du 26 décembre 2026, demande de la porteuse du projet ; `docs/CHOIX.md` §99 et §100). *Critères :* « Lancer la commande » en haut de la page, sans perdre une saisie ; confirmation à partir de 500 pièces ; une date oubliée se corrige sur place ; un envoi, des pièces abîmées et une ouvrière ajoutée se confirment à l'écran ; un refus nomme le travail, jamais un numéro de carte. *Fait :* PR 184 et 186. La suite est la tâche 8.36.
- ☑ **8.35 Prénoms tunisiens dans les données de départ** (demande du 26 décembre 2026, `docs/CHOIX.md` §102). *Critères :* une base déjà remplie change au démarrage suivant, sans perdre le travail ; les prénoms saisis par la propriétaire ne changent pas.
- ☑ **8.36 Suite du test des formulaires** (demande du 31 décembre 2026). *Critères :* un envoi demande une confirmation ; ni code ni place « 0 » à deviner dans les formulaires ; le bouton de l'assistant ne recouvre aucun bouton ; « Robe » puis « robe » ne créent pas deux articles.
- ☑ **8.37 Corriger ou retirer une ouvrière, renommer un article ou une opération** (ADR 0068, demande du 1er janvier 2027). *Critères :* tout se fait par formulaire ; retirée, elle n'est plus au plan, au grand écran ni au pointage, et son travail est à redonner ; ses pointages passés sont gardés ; elle peut revenir avec le même code ; un nom déjà pris est refusé, sans perdre la saisie.
- ☑ **8.38 Confirmer un envoi, et trois parcours testés** (demande du 1er janvier 2027, `docs/CHOIX.md` §105). *Critères :* la page d'une commande confirme un envoi reçu, des pièces abîmées et le résultat d'une retouche ; une correction de pointage se confirme, un refus garde la saisie, le lot se choisit par son nom ; un envoi refusé par la boutique ne montre qu'une consigne.
- ☑ **8.39 Modèles gratuits de NVIDIA** (ADR 0069, demande du 1er janvier 2027). *Critères :* avec la clé `ATELIER_NVIDIA_API_KEY`, trois modèles de plus dans « Paramètres » ; sans elle, rien ne change ; un seul sert de relais, après Gemini et OpenRouter ; `--secours nvidia` le note. Reste l'essai réel, avec une clé.
- ☐ **8.40 Réponses de l'assistant concises et précises** (demande du 1er janvier 2027). *Critères :* la réponse d'abord, quatre phrases au plus, chiffres et dates exacts des outils ; alertes, refus et questions gardés. Codée, simulée par des agents (26 sur 27) ; reste l'eval réelle.
- ☑ **8.41 Lots de la veille** (ADR 0070, demande du 1er janvier 2027). *Critères :* un lot commencé compte pour ce qui reste à faire, dans le plan et dans le total ; une nuit sans départ pointé ne compte pas ; le lendemain, un départ oublié est à corriger depuis l'accueil, il ne manque que l'heure ; les lots en pause sont comptés à l'accueil, sans prénom ; rien ne change pour l'assistant.
- ☑ **8.42 Nuit d'un départ oublié** (ADR 0071, demande du 1er janvier 2027). *Critères :* un lot fini le lendemain sans départ noté n'entre pas dans la médiane ; un lot en pause la nuit est mesuré comme avant.
- ☑ **8.43 Modèles de secours toujours visibles** (ADR 0072, demande du 1er janvier 2027). *Critères :* « Paramètres » montre tous les secours, dans l'ordre d'essai ; sans clé, « Clé manquante » et comment l'ajouter, sans bouton « Utiliser » ; aucune clé affichée.

## Auto-apprentissage : retiré (ADR 0053)
Tâches A.1 à A.3, lancées le 21 décembre 2026 et retirées par la porteuse du projet le 24 décembre 2026, avant tout essai réel.

## Écrans : lots rangés par commande
Décision de la porteuse du projet (23 décembre 2026). Fait évoluer le tableau « À faire » (tâche 4.6), sans nouvel écran ni nouvelle entrée de menu. Plan à valider avant de coder.
- ☑ **4.8 Lots par commande** (tâche 8.2, PR 121). *Critères :* chaque commande lancée et non terminée montre son avancement et s'ouvre sur ses lots ; chaque lot montre son opération en cours et son état (à faire, en cours, en pause, bloqué, terminé) ; les lots pas encore commencés sont visibles ; les décisions à prendre restent en tête ; lecture seule, état lu dans les pointages ; aucune ouvrière nommée (ADR 0024) ; lisible sur téléphone et sans JavaScript.

## Étape 6 bis : après la démo (rôles, obligatoire avant toute donnée réelle sur internet)
Fait en avance pour l'atelier d'essai (ADR 0057) : cookie `Secure`, limite des échecs de connexion, code d'installation.

Reporté de l'étape 6 par la porteuse du projet (21 décembre 2026), ADR 0034 point 9. Plan détaillé à proposer après la démo.
- ⊘ Jeton CSRF lié à la session (champ caché par macro Jinja, en-tête `X-CSRF-Token` pour htmx, cookie temporaire pour `/connexion`).
- ⊘ Délai progressif des échecs : connexion par adresse, pointage par adresse et par code, plafonné, compteur en base ; remplace le délai fixe de 2 secondes.
- ⊘ Commande `python -m atelier.auth debloquer` (efface les compteurs, tracé `auth_counters_cleared`).
- ⊘ Expiration paramétrable (`ATELIER_SESSION_HOURS`) et cookie `Secure` réglable (`ATELIER_COOKIE_SECURE`, vrai obligatoire avant hébergement).
- ⊘ Plusieurs comptes.

## Hors démo : pause sur consigne et première pièce (étape 5)
- ⊘ 5.1 Pause sur consigne : correction tracée, replanification, reprise. Après la démo (ADR 0024).
- ⊘ 5.2 Première pièce bloquante, une fois par opération et par commande. Après la démo (ADR 0024).

## S'il reste du temps
Correction après coupe, documents imprimables, tableau de bord.

## Après la démo
QR et lecteur, nettoyage, métrage et retrait, heures supplémentaires, arabe, mode sans boutique, comparaison de modèles avec l'eval (Haiku 5.5, puis éventuellement un modèle local).

Interface en React (décision de la porteuse du projet du 12 décembre 2026) : demande un nouvel ADR, car l'ADR 0027 retient htmx.

## Décisions à prendre avant un usage réel
- Autorisation INPDP et avis juridique.
- Hébergement, région et sauvegardes (ADR 0017).
- Une seconde clé API éventuelle pour la comparaison de modèles.

## Idées (hors étape)
- CI : le test de contrat de l'adaptateur HTTP tourne en CI depuis la tâche 1.8 (`tests/test_shop_http.py`) ; les tests propres au serveur factice (`tools/boutique-mock/tests`) restent hors CI.
- Envoi : quantités choisies par la propriétaire (aujourd'hui toutes les pièces prêtes partent ensemble) ; nouvel essai automatique après `Retry-After` (aujourd'hui bouton « Renvoyer »).
- Seuil de la médiane réglable à l'écran (aujourd'hui variable `ATELIER_MEDIAN_MIN_BATCHES`).
- Coupe : quantité coupée à 0, refusée pour l'instant ; règle à confirmer par la propriétaire. (Le surplus de coupe est décidé : `docs/CHOIX.md` §26.)
- Taille de lot par défaut réglable à l'écran (aujourd'hui variable `ATELIER_DEFAULT_BATCH_SIZE`).
- Rejeu automatique du scénario `docs/archive/essai-1-9.md` contre les conteneurs (le rejeu du 12 décembre 2026 a été fait par un script jetable qui soumet les formulaires des pages) : test de fumée avant chaque démo.
- Pointage : rôle « responsable d'atelier » qui corrigerait les pointages. Aujourd'hui, seule la propriétaire le fait (tâche 2.4, présence en un clic en 7.4) ; la SPEC ne connaît que la propriétaire et les ouvrières.
- Pointage : la responsable d'atelier peut générer pour une ouvrière un code temporaire, valable seulement la journée en cours (code oublié), tracé.
- Plan : règles enregistrées en base au premier affichage de `/plan` ; les enregistrer à l'installation (migration ou démarrage).
- Coût de l'agent : durée d'une heure pour le cache de la consigne si le journal (`cache_write_tokens`) montre des messages espacés de 5 à 60 minutes ; garder stable le début de l'historique du chat (aujourd'hui fenêtre glissante de 20 messages).
