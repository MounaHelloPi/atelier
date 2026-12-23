# Atelier de confection : agent de pilotage

Le code prépare et vérifie le plan de travail d'un petit atelier de confection, l'agent traduit les demandes en texte libre, la propriétaire décide.

**Essayer sans installation ni connexion :** [simulation de planification](https://mounahellopi.github.io/atelier/)

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)
[![CI](https://github.com/MounaHelloPi/atelier/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![Données fictives](https://img.shields.io/badge/donn%C3%A9es-fictives-lightgrey)

## Ce que fait l'atelier

L'atelier suit le travail d'un atelier de 12 personnes au plus, de l'ordre de fabrication à l'entrée en stock.

- **Le code construit le plan** à partir des règles de [`regles.txt`](src/atelier/planning/regles.txt), puis le vérifie : absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé. Un plan refusé n'est jamais affiché.
- **Tout se fait par formulaire**, sans agent : commande urgente choisie ou ajoutée, présence corrigée en un clic, bouton « Replanifier ».
- **Un seul agent** comprend le texte libre du chat et appelle les mêmes fonctions que les formulaires.
- **La propriétaire valide** chaque plan et chaque mise à jour ; elle peut refuser et demander un autre plan.
- **Les ouvrières pointent** avec un code, sans nom.

## Parcours

```mermaid
flowchart LR
    A[Formulaires] --> P[Plan construit par le code]
    T[Texte libre] --> L[Agent] --> P
    P --> C[Vérification par le code]
    C --> D{Propriétaire}
    D -- refuse --> P
    D -- valide --> E[Lots et pointage]
    E --> F[Retouche si besoin]
    F --> G[Envoi en stock]
    E --> G
```

## Principes

| Principe | Ce que cela veut dire |
|---|---|
| L'agent propose | La propriétaire décide. L'agent n'écrit jamais en base : il appelle des fonctions du backend à droits limités. |
| Codes sans noms | L'agent ne reçoit que des codes d'ouvrières, jamais de nom. |
| Tout est tracé | Chaque décision de l'agent est tracée et rejouable. Le journal est en ajout seul. |
| Pas d'évaluation individuelle | Ni rendement, ni retard, ni classement par ouvrière. On montre les blocages et leur cause. |
| Calculs en code | Totaux, durées, médianes et blocages sont calculés par le code, pas par le modèle. |

## Démarrer en 5 minutes

### Avec Docker (démo locale)

Docker Compose 2.24 ou plus. Clé de l'agent facultative, dans un fichier `.env` (modèle : `.env.example`).

```bash
docker compose up -d --build
```

Ouvrir http://localhost:8000. Une boutique factice tourne sur http://localhost:8081. Les deux ne s'ouvrent que sur ce poste.

Mode démo, avec une semaine de travail fictive déjà remplie :

```bash
docker compose -f compose.yaml -f compose.demo.yaml up -d --build
```

Détails, arrêt et remise à zéro : [docs/installation.md](docs/installation.md).

### Sans Docker

Installation et serveur (bash) :

```bash
pip install -e ".[dev]"
uvicorn --factory atelier.main:create_app --reload
```

Mode démo sur une base neuve (PowerShell, comme dans docs/installation.md) :

```powershell
$env:DATABASE_URL = "sqlite:///demo.db"; $env:ATELIER_DEMO_NOW = "2027-01-15T09:00"
alembic upgrade head
python -m atelier.demo
uvicorn --factory atelier.main:create_app
```

Sans clé API, seul le texte libre du chat est coupé : les formulaires et « Replanifier » marchent.

## État du projet

- Étapes 1 à 4 terminées. Étape en cours : 7, planification autonome. Priorités : [docs/FEUILLE-DE-ROUTE.md](docs/FEUILLE-DE-ROUTE.md).
- Fait : planificateur en code, « Replanifier » sans agent, formulaires.
- Encore confié à l'agent : le plan demandé après un imprévu décrit en texte libre.
- À venir : proposition de plusieurs changements à la fois par l'agent (en attente de l'eval avec le vrai modèle), démo revue, répétition dans Docker.
- Démo prévue le 15 janvier 2027 (déroulé : [docs/demo.md](docs/demo.md)).
- Données fictives uniquement. Base SQLite jusqu'à la démo.

## Tests

```bash
pytest
ruff check . && ruff format --check .
python -m tools.eval --a-blanc
```

Les tests n'appellent jamais le vrai modèle. `python -m tools.eval` sans option lance l'eval des consignes avec le vrai modèle : voir [tools/eval/README.md](tools/eval/README.md).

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
tools/apprentissage/  rapport des écarts et règles proposées
tools/boutique-mock/  serveur factice de la boutique
tools/docker/       script de démarrage Windows
docs/               feuille de route, installation, démo, planification, glossaire, choix
docs/adr/           décisions d'architecture
docs/annexes/       copie du contrat de la boutique
docs/archive/       documents remplacés
site/               simulation de planification en ligne (GitHub Pages)
```

## Pour aller plus loin

- [SPEC.md](SPEC.md) : périmètre, rôles, parcours.
- [docs/FEUILLE-DE-ROUTE.md](docs/FEUILLE-DE-ROUTE.md) : priorités avant et après la démo.
- [docs/](docs/) : installation, démo, planification, glossaire.
- [docs/adr/](docs/adr/README.md) : décisions d'architecture.
- [CLAUDE.md](CLAUDE.md) : règles de travail avec Claude Code.
