# Atelier de confection : agent de pilotage

Un agent prépare le plan de travail d'un petit atelier de confection, le code le vérifie, la propriétaire décide.

[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)
[![CI](https://github.com/MounaHelloPi/atelier/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![Données fictives](https://img.shields.io/badge/donn%C3%A9es-fictives-lightgrey)

## Ce que fait l'atelier

L'atelier suit le travail d'un atelier de 12 personnes au plus, de l'ordre de fabrication à l'entrée en stock.

- **Un seul agent** construit le plan à partir de règles écrites en français.
- **Le code vérifie** ce plan : absentes, compétences, ordre des opérations, lots oubliés ou en double, lot en cours non déplacé. Un plan refusé n'est jamais affiché.
- **La propriétaire valide** chaque plan et chaque mise à jour, depuis le chat ou depuis les formulaires si l'agent est en panne.
- **Les ouvrières pointent** avec un code, sans nom.

## Parcours

```mermaid
flowchart LR
    A[Ordre de fabrication] --> B[Plan proposé par l'agent]
    B --> C{Vérification par le code}
    C -- refusé --> B
    C -- accepté --> D[Validation par la propriétaire]
    D --> E[Lots et pointage]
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

Sans clé, tout fonctionne sauf l'agent : le plan se fait alors à la main.

## État du projet

- Étapes 1 à 4 terminées. Étape en cours : préparation de la démo.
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
tools/boutique-mock/  serveur factice de la boutique
tools/docker/       script de démarrage Windows
docs/               installation, démo, planification, glossaire, choix
docs/adr/           décisions d'architecture
docs/annexes/       copie du contrat de la boutique
site/               pages du site GitHub Pages
```

## Pour aller plus loin

- [SPEC.md](SPEC.md) : périmètre, rôles, parcours.
- [docs/](docs/) : installation, démo, planification, glossaire.
- [docs/adr/](docs/adr/README.md) : décisions d'architecture.
- [CLAUDE.md](CLAUDE.md) : règles de travail avec Claude Code.
- Site du projet : https://mounahellopi.github.io/atelier/ (une fois activé).
