# Atelier de confection : agent de pilotage

Le code prépare et vérifie le plan de travail d'un petit atelier de confection, l'agent traduit les demandes en texte libre, la propriétaire décide.

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)
[![CI](https://github.com/MounaHelloPi/atelier/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![Données fictives](https://img.shields.io/badge/donn%C3%A9es-fictives-lightgrey)

## Ce que fait l'atelier

L'atelier suit le travail d'un atelier de 12 personnes au plus, de l'ordre de fabrication à l'entrée en stock.

- **Le code construit le plan** à partir des règles de [`regles.txt`](src/atelier/planning/regles.txt), puis le vérifie : absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé. Un plan refusé n'est jamais affiché.
- **Tout se fait par formulaire**, sans agent : commande, travail du jour choisi par tickets, présence, machine en panne, matière manquante.
- **Un seul agent**, l'assistant, traduit le texte libre en appels aux mêmes fonctions que les formulaires. Il montre ce qu'il a compris, les effets et le nouveau plan ; rien n'est enregistré avant la validation, et tout s'annule tant que le travail n'a pas avancé.
- **La propriétaire valide** chaque plan et chaque mise à jour. Si elle refuse un plan, elle dit ce qui ne va pas : le code en refait un qui en tient compte, ou explique pourquoi il ne change pas.
- **Les ouvrières pointent** avec un code. Partout ailleurs, on les désigne par leur prénom.

## Les écrans

Le menu mène à tous les écrans, dans cet ordre :

| Entrée | Ce qu'on y fait |
|---|---|
| **Accueil** | Voir la prochaine chose à faire et les décisions en attente. |
| **À faire** | Suivre les commandes, chacune avec ses lots, et noter ce qui manque. |
| **Commandes** | Ajouter une commande ; la corriger, la suspendre ou l'annuler, même lancée. |
| **Planifier** | Choisir le travail du jour, par clic ou glisser-déposer. |
| **Plan du jour** | Voir qui fait quoi, changer une ouvrière, valider ou refuser le plan. |
| **Envois** | Envoyer en stock les pièces prêtes. |
| **Assistant** | Écrire en texte libre. Un compteur montre en direct les tokens, le contexte et les outils appelés. |
| **Mon atelier** | Ouvrières, machines, articles, opérations. |
| **Écrans pour l'atelier** | Grand écran, pointage. |
| **Paramètres** | Afficher ou non le compteur de l'assistant. |

Le **mode démo** affiche le compteur de l'assistant (contexte, tokens, outils appelés) ; il se règle dans « Paramètres ».

## Parcours

```mermaid
flowchart LR
    T[Texte libre] --> L[Agent] --> P[Plan construit par le code]
    A[Formulaires] --> P
    P --> C[Vérification par le code]
    C --> D{Propriétaire}
    D -- refuse --> M[Ce qui ne va pas]
    M --> P
    D -- valide --> E[Lots et pointage]
    E --> F[Retouche si besoin]
    F --> G[Envoi en stock]
    E --> G
```

1. **Demander.** Par formulaire, ou en texte libre : l'agent traduit alors la phrase en appels aux mêmes fonctions.
2. **Planifier.** Le code construit le plan à partir des règles, puis le vérifie. Même atelier, mêmes règles : même plan.
3. **Décider.** La propriétaire valide, donne elle-même un travail à une autre ouvrière, ou refuse en disant ce qui ne va pas : une commande à passer d'abord, une ouvrière trop chargée, un lot qui change trop de mains. Sa demande vaut pour le plan suivant seulement ; les règles ne changent pas.
4. **Travailler.** Les ouvrières pointent leurs lots avec leur code.
5. **Terminer.** Retouche si besoin, puis envoi en stock.

## Principes

| Principe | Ce que cela veut dire |
|---|---|
| L'agent propose | La propriétaire décide. L'agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités. |
| Prénoms, pas de codes | L'assistant désigne les ouvrières par leur prénom, comme les écrans ; le code ne sert qu'à pointer (ADR 0062). |
| Tout est tracé | Chaque décision de l'agent est tracée et rejouable. Le journal est en ajout seul. |
| Pas d'évaluation individuelle | Ni rendement, ni retard, ni classement par ouvrière. On montre les blocages et leur cause. |
| Calculs en code | Totaux, durées, médianes et blocages sont calculés par le code, pas par le modèle. |

## Démarrer en 5 minutes

### Avec Docker

Docker Compose 2.24.4 ou plus. Clé de l'agent facultative, dans un fichier `.env` (modèle : `.env.example`).

```bash
docker compose up -d --build
```

Ouvrir http://localhost:8000. La première fois, l'atelier demande de créer le mot de passe de la propriétaire, puis s'ouvre. En secours, ou si le mot de passe est oublié :

```bash
docker compose exec atelier python -m atelier.auth definir-mot-de-passe
```

Une boutique factice tourne sur http://localhost:8081. Les deux ne s'ouvrent que sur ce poste.

L'atelier s'ouvre avec une semaine de travail fictive, terminée la veille. Les données sont dans PostgreSQL, gardées dans le volume `atelier-postgres`.

Sous Windows, si la clé est enregistrée dans les variables du compte, ce script PowerShell la transmet à Docker :

```powershell
powershell -ExecutionPolicy Bypass -File tools/docker/demarrer.ps1
```

Détails, arrêt et remise à zéro : [docs/installation.md](docs/installation.md).

### Pour développer

La base reste celle de Docker, le serveur se recharge à chaque changement de code. Arrêter d'abord l'atelier de Docker, qui utilise le même port :

```bash
pip install -e ".[dev]"
docker compose stop atelier
docker compose up -d postgres
alembic upgrade head
python -m atelier.starting_data --si-vide
uvicorn --factory atelier.main:create_app --reload
```

Sans clé API, seul l'assistant est coupé : les formulaires et la planification marchent.

## État du projet

- Étapes 1 à 4 terminées. Étape en cours : 7, planification autonome. Priorités : [docs/FEUILLE-DE-ROUTE.md](docs/FEUILLE-DE-ROUTE.md).
- Fait : planificateur en code, formulaires, nouveaux écrans, mode démo à l'écran, assistant qui propose plusieurs changements à la fois.
- Eval réelle acceptée le 24 décembre 2026 : 31 cas sur 31 ([rapport](docs/eval/lot-agent.md)).
- À venir : répétition complète dans Docker, vidéo de secours.
- Démo prévue le 15 janvier 2027 (déroulé : [docs/demo.md](docs/demo.md)).
- Données fictives uniquement. Base PostgreSQL.

## Tests

Sur PostgreSQL : chaque test crée puis efface sa propre base, jamais celle de l'atelier.

```bash
docker compose up -d postgres
pytest -n auto
ruff check . && ruff format --check .
python -m tools.eval --a-blanc
```

`-n auto` lance les tests en parallèle ; `pytest` seul marche aussi, en plus lent. Sur GitHub, une pull request sans code (documentation, hébergement) ne lance que quelques tests (ADR 0059).

Les tests n'appellent jamais le vrai modèle, `--a-blanc` non plus. L'eval réelle, elle, consomme du crédit API :

```bash
python -m tools.eval --nom essai --comparer docs/eval/lot-agent.json
```

Elle compare le résultat à une eval précédente. Détails et verdicts : [tools/eval/README.md](tools/eval/README.md).

## Arborescence

```
src/atelier/        application FastAPI : modèles, services, écrans, chat, planification
  planning/         construction et vérification du plan
  chat/             chat avec l'agent
  templates/        pages Jinja et htmx
  locales/          catalogues de traduction
migrations/         migrations Alembic
tests/              tests pytest (modèle simulé)
tools/eval/         eval des consignes de l'agent
tools/boutique-mock/  serveur factice de la boutique
tools/docker/       script de démarrage Windows
docs/               feuille de route, installation, démo, planification, glossaire, choix
docs/adr/           décisions d'architecture
docs/annexes/       copie du contrat de la boutique
docs/archive/       documents remplacés
```

## Pour aller plus loin

- [SPEC.md](SPEC.md) : périmètre, rôles, parcours.
- [docs/FEUILLE-DE-ROUTE.md](docs/FEUILLE-DE-ROUTE.md) : priorités avant et après la démo.
- [docs/guide-du-code.md](docs/guide-du-code.md) : comprendre le code quand on débute en Python.
- [docs/](docs/) : installation, démo, planification, glossaire.
- [docs/adr/](docs/adr/README.md) : décisions d'architecture.
- [CLAUDE.md](CLAUDE.md) : règles de travail avec Claude Code.
