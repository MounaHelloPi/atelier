# Planification de la phase 0a

Légende : ☐ à faire · ◐ en cours · ☑ terminé. Un seul jalon en cours à la fois (voir `CLAUDE.md`).
Chaque tâche a ses critères d'acceptation ; elle n'est terminée que si ceux-ci sont vérifiés et que `pytest` et `ruff` sont verts.

## J0 Socle (en cours, suspendu)
> Suspendu jusqu'après la démo Rana, prévue entre le 2026-12-25 et début janvier 2027 : aucun code atelier d'ici là (ADR 0010). Reprise à la tâche 0.2, après la démo : retirer cette mention et remettre à jour la ligne « État » de `CLAUDE.md`.

- ☑ **0.1 Dépôt installable.** `pyproject.toml`, structure `src/atelier`, `ruff`, `pytest`, `.env.example`. *Critère :* `pip install -e ".[dev]"`, `pytest` et `ruff check .` passent sur un clone neuf.
- ☐ **0.2 Modèle de données de base.** Lot, bobine, matelas, article, variante, opération, personne (identifiant anonyme séparé du nom), événement. SQLAlchemy 2 et première migration Alembic. *Critère :* migration appliquée sur SQLite vide, tests de contraintes.
- ☐ **0.3 Machine à états du lot.** États et transitions de la chaîne de 15 étapes. *Critère :* toute transition interdite est refusée, testée ; chaque transition écrit un événement.
- ☐ **0.4 Journal d'événements en ajout seul.** *Critère :* aucune modification ni suppression possible depuis le code applicatif ; test qui le prouve.
- ☐ **0.5 Paramètres fictifs isolés.** Un fichier unique (régime 48 h, taux d'heures supplémentaires, temps standard, seuils). *Critère :* aucun de ces nombres en dur ailleurs dans le code.
- ☐ **0.6 Générateur de données fictives.** `Faker`, graine fixe. *Critère :* deux exécutions donnent exactement les mêmes données.
- ☐ **0.7 Squelette FastAPI.** `atelier.main:app`, route de santé, erreurs RFC 7807. *Critère :* `uvicorn` démarre, test de la route de santé.

## J1 QR et documents
- ☐ 1.1 Identifiants opaques préfixés (B, L, O, Z), génération et lecture. *Critère :* aucun nom ni donnée personnelle dans un identifiant ; préfixe inconnu refusé.
- ☐ 1.2 QR et badges en PDF (ReportLab, qrcode). *Critère :* PDF généré, QR relu par un décodeur dans un test.
- ☐ 1.3 Fiche de lot et coupons par opération. *Critère :* un lot de 10 pièces produit sa fiche et un coupon par opération de sa gamme.
- ☐ 1.4 Checklists (pièces coupées, contrôle final) en PDF imprimable.

## J2 Pointage et coupons
- ☐ 2.1 Page de scan (Jinja, HTMX) qui accepte l'entrée clavier du scanner.
- ☐ 2.2 Présence : arrivée, départ, sortie et retour, en minutes réelles ; sortie non payée.
- ☐ 2.3 Coupons : scan, rejet d'un coupon déjà scanné, lot « en cours » si un coupon manque.
- ☐ 2.4 Corrections manuelles tracées, signalées au gérant si répétées.
- ☐ 2.5 Procédure de repli papier documentée (`docs/repli-papier.md`).

## J3 Plan du jour et matière
- ☐ 3.1 Fonctions du backend à droits limités appelées par les agents (aucune écriture directe).
- ☐ 3.2 Agent de planification (SDK Anthropic, sorties validées) : plan du jour, capacité réelle, heures supplémentaires proposées avec leur coût. *Critère :* testé sur des scénarios fictifs rejouables, sans appel réel au modèle dans les tests.
- ☐ 3.3 Agent plan de coupe et matière : métrage prévu, correction du retrait.
- ☐ 3.4 Signalement d'instruction incorrecte : étape en pause, transmission au gérant.
- ☐ 3.5 Journal du coût par appel d'agent (modèle, tokens, lot).

## J4 Qualité
- ☐ 4.1 Première pièce validée avant le reste du lot.
- ☐ 4.2 Défauts enregistrés (type, opération, poste, classe critique/majeur/mineur).
- ☐ 4.3 Agrégation hebdomadaire : trois causes principales proposées.

## J5 Intégration boutique
- ☐ 5.1 Client de la boutique (listes de référence avec ETag, création d'article, entrées de stock, lecture des commandes avec curseur). *Critère :* tests contre `tools/boutique-mock` et conformité aux schémas de l'annexe.
- ☐ 5.2 Récepteur de webhook : vérification de la signature (« horodatage.corps »), fenêtre de 5 minutes, `X-Key-Id` à deux secrets, `event_id` déjà reçu ignoré, réponse en moins de 5 secondes.
- ☐ 5.3 Rattrapage périodique par `GET /orders` si une notification manque.
- ☐ 5.4 Gestion des erreurs 409, 422 et 404 sans doublon d'entrée de stock (même `batch_id` en cas de rejeu).

## J6 Tableau de bord gérant
- ☐ 6.1 Streamlit en lecture seule : retards, rendement collectif, taux de défauts, coût de l'IA par lot.

## Décisions ouvertes (phase 0b)
- Régime 40 h ou 48 h, taux d'heures supplémentaires (convention collective du textile).
- Validation par un avocat en droit social, déclaration INPDP, règlement intérieur.
- Hébergeur cloud et région (règles de transfert hors de Tunisie), moyen de paiement en devises pour l'API Claude.
- Gammes de montage validées par un expert, pilote chez un atelier partenaire, recrutement de l'assistante, prime collective, note aux équipes en arabe.
- Lecture fiable des feuilles manuscrites par photo, à tester sur de vrais documents.

## Idées (hors jalon)
- CI (ADR 0011) : ajouter la vérification des migrations Alembic sur SQLite vide avec la tâche 0.2, puis les tests de conformité contre `tools/boutique-mock` et l'annexe OpenAPI avec J5.
