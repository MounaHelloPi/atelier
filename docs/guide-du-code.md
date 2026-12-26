# Comprendre le code, quand on débute en Python

Ce guide s'adresse à quelqu'un qui sait ce qu'est un programme, mais qui lit du Python pour la première fois. Il suit un clic de l'écran jusqu'à la base, explique les notions de Python là où elles servent, puis montre comment faire un premier changement.

Les extraits viennent du dépôt au 26 décembre 2026. « … » marque une partie retirée. Si un extrait et le code diffèrent, le code a raison.

**Par où commencer, selon le temps disponible :**
- 15 minutes : les parties 1 et 2, puis la partie 4.
- Une heure : tout lire, puis faire les essais de la partie 9.
- Avant un premier changement : les parties 10 et 11.

## 1. L'idée générale

L'atelier est un site web. Le navigateur demande une page ou envoie un formulaire ; un programme Python répond et range les données dans une base PostgreSQL.

```mermaid
flowchart LR
    N[Navigateur] -->|clic, formulaire| W["Écrans<br/>web_*.py"]
    W --> M["Métier<br/>machines.py, punching.py, planning/…"]
    M --> B["Tables<br/>models.py"]
    B --> P[(PostgreSQL)]
    W -->|page HTML| N
    C["Assistant<br/>chat/"] --> M
```

Trois idées expliquent presque tout le code :
1. **Un écran ne décide rien.** Il lit le formulaire, appelle une fonction du métier, puis affiche le résultat.
2. **Les formulaires et l'assistant passent par les mêmes fonctions.** Une règle est donc écrite une seule fois.
3. **Le code calcule, l'assistant traduit.** Le plan de travail est construit et vérifié par du Python ordinaire. L'intelligence artificielle ne sert qu'à comprendre une phrase libre.

## 2. Où se trouve quoi

Tout le programme est dans `src/atelier/`.

| Je cherche… | J'ouvre… |
|---|---|
| le démarrage du site | `main.py` |
| les réglages (adresse de la base, clés…) | `config.py` |
| les tables de la base | `models.py` |
| la connexion à la base | `db.py` |
| un écran | `web_*.py`, et sa page dans `templates/` |
| un texte affiché | `locales/fr.json` |
| les couleurs et la mise en page | `static/atelier.css` |
| une règle métier | le fichier qui porte son nom : `machines.py`, `orders.py`, `punching.py`, `shipments.py`… |
| la construction du plan | `planning/` |
| l'assistant | `chat/` |
| l'appel aux modèles (Claude, Gemini…) | `llm/` |
| qui a le droit d'ouvrir quelle page | `guards.py` |
| le journal de tout ce qui se passe | `events.py` |

À côté : `tests/` vérifie le code, `migrations/` fait évoluer les tables, `docs/adr/` explique le pourquoi des décisions. Quand un commentaire dit « ADR 0043 », ouvrir le fichier `docs/adr/0043-…`.

Le code est en anglais, l'écran en français. Les mots qui reviennent le plus :

| Dans le code | À l'écran ou dans l'atelier |
|---|---|
| `worker` | ouvrière |
| `owner` | propriétaire |
| `order`, `ProductionOrder` | commande (ordre de fabrication) |
| `card` | carte de travail : une coupe, un lot sur une opération, ou une retouche |
| `batch` | lot |
| `punch` | pointage |
| `skill` | compétence |
| `shipment` | envoi |
| `snapshot` | photo de l'atelier à un instant |

Le reste du vocabulaire est dans [`glossaire.md`](glossaire.md).

## 3. Le Python qu'il faut pour lire ce code

### Fichiers, modules et imports
Chaque fichier `.py` est un **module**. On prend ce dont on a besoin ailleurs avec `import` :

```python
from atelier.machines import add_machine, set_running
```

Cela se lit : « dans `src/atelier/machines.py`, prendre `add_machine` et `set_running` ».

### L'indentation remplace les accolades
Ce qui est décalé vers la droite appartient à la ligne du dessus, celle qui finit par `:`. Un mauvais décalage change le sens du programme.

### Lire une fonction
Voici une fonction entière de `machines.py` :

```python
def set_running(session: Session, machine: Machine, *, actor: str) -> None:
    if machine.down_since is not None:
        machine.down_since = None
        _record(session, "machine.running", machine, actor)
```

- `def` crée une fonction.
- `machine: Machine` : le paramètre `machine` est de type `Machine`. C'est une **annotation**. Python ne la vérifie pas en marche ; elle aide la personne qui lit et l'éditeur.
- `*` : tout ce qui suit se donne par son nom. On doit écrire `set_running(session, m, actor="owner")`.
- `-> None` : la fonction ne renvoie rien. `None` est le « rien » de Python, comme `null` ailleurs.
- `_record` : le `_` au début veut dire « interne à ce fichier ». C'est une convention, pas une interdiction.

`str | None` se lit « un texte, ou rien ».

### La chaîne entre `"""`
Placée au début d'un fichier, d'une classe ou d'une fonction, elle explique à quoi il sert. C'est la **docstring**. Ici, elle est en français et dit souvent *pourquoi* : la lire en premier.

### Listes, ensembles, dictionnaires
| Écriture | Nom | Usage |
|---|---|---|
| `[1, 2, 2]` | liste | dans l'ordre, avec des doublons possibles |
| `{1, 2}` | ensemble (`set`) | sans doublon ; `frozenset` ne se modifie plus |
| `{"nom": "Piqueuse"}` | dictionnaire | une clé donne une valeur |
| `(1, 2)` | tuple | liste courte qui ne se modifie pas |

### Les compréhensions
Une boucle qui fabrique une liste ou un ensemble s'écrit souvent en une ligne :

```python
running = {m.operation_id for m in known if m.down_since is None}
```

De gauche à droite : « l'opération de chaque machine `m` de `known`, si elle n'est pas en panne ». La version longue, équivalente :

```python
running = set()
for m in known:
    if m.down_since is None:
        running.add(m.operation_id)
```

### Classes et `@dataclass`
Une **classe** décrit une sorte d'objet. `@dataclass` écrit à notre place le code qui range les valeurs :

```python
@dataclass(frozen=True)
class Rules:
    ranking: tuple[Criterion, ...]
```

`frozen=True` : une fois créé, l'objet ne change plus. Le code l'utilise beaucoup, car une valeur qui ne bouge pas ne surprend personne.

### Les décorateurs, ces lignes qui commencent par `@`
Un **décorateur** ajoute quelque chose à la fonction ou à la classe écrite juste dessous. `@app.get("/machines")` veut dire : « quand le navigateur demande l'adresse `/machines`, appeler cette fonction ».

### Les erreurs
`raise` signale un problème et arrête la fonction. `try` et `except` le rattrapent plus haut. Dans le projet, une saisie refusée est toujours une erreur qui porte la **clé** du message à afficher :

```python
raise MachineError("machine.error.name")
```

### `with` : ouvrir, puis fermer à coup sûr
```python
with factory() as session:
    return page(request, session)
```
À la sortie du bloc, la session de la base est fermée, même après une erreur.

### `async` et `await`
Le serveur répond à plusieurs personnes à la fois. `await` veut dire : « j'attends, occupe-toi des autres pendant ce temps ». Ici, on en voit surtout pour lire un formulaire : `await read_form(request)`.

### Pour qui vient de Java
| Java | Python, dans ce projet |
|---|---|
| `null` | `None` |
| `this` | `self`, écrit en premier paramètre |
| constructeur | `__init__`, ou `@dataclass` |
| `record` | `@dataclass(frozen=True)` |
| `interface` | `Protocol` (voir `llm/port.py`) |
| `Optional<String>` | `str \| None` |
| `stream().filter().map()` | une compréhension |
| `@GetMapping` de Spring | `@app.get` de FastAPI |
| entité JPA | classe SQLAlchemy de `models.py` |
| Thymeleaf | Jinja, dans `templates/` |
| Flyway | Alembic, dans `migrations/` |
| JUnit | pytest |
| `pom.xml` | `pyproject.toml` |

Deux surprises fréquentes : les types ne sont pas vérifiés en marche, et une fonction peut vivre seule dans un fichier, sans classe autour.

## 4. Suivre un clic : « Noter en panne »

La propriétaire ouvre « Machines » et clique sur « Noter en panne ». Garder les fichiers ouverts à côté aide beaucoup.

```mermaid
sequenceDiagram
    participant N as Navigateur
    participant G as guards.py
    participant W as web_machines.py
    participant M as breakdowns.py et machines.py
    participant B as Base
    N->>G: POST /machines/3/panne
    G->>W: propriétaire connectée, on continue
    W->>M: break_down(machine 3)
    M->>B: machine en panne, lots libérés, journal
    W->>B: commit : tout est gardé
    W-->>N: retourne sur /machines
    N->>W: GET /machines
    W-->>N: page à jour
```

**1. La page.** Dans `templates/machines.html`, le bouton est dans un petit formulaire. Une fois rempli par le serveur, il donne à peu près :

```html
<form method="post" action="/machines/3/panne">
  <button type="submit">Noter en panne</button>
</form>
```

`GET` demande une page sans rien changer. `POST` envoie une action.

**2. La garde.** Avant toute page, `require_owner` (`guards.py`) vérifie que la propriétaire est connectée. Tout est fermé par défaut : seules les adresses de `PUBLIC_ROUTES` sont ouvertes, comme le pointage.

**3. L'écran.** Dans `web_machines.py` :

```python
@app.post("/machines/{machine_id}/panne")
def post_down(request: Request, machine_id: int) -> Response:
    def action(session: Session, machine: Machine) -> None:
        break_down(
            session,
            machine,
            at=clock(),
            actor=OWNER,
            min_batches=settings.median_min_batches,
            locale=locale,
        )

    return change(request, machine_id, action)
```

FastAPI prend le `3` de l'adresse et le donne dans `machine_id`, déjà converti en nombre. La fonction `action` est écrite *dans* une autre fonction, puis passée à `change` sans être appelée tout de suite : en Python, une fonction se transmet comme une valeur.

**4. La transaction.** `change` est commune à tous les boutons de l'écran :

```python
with factory() as session:
    machine = session.get(Machine, machine_id)
    if machine is None or not machine.active:
        raise HTTPException(404)
    try:
        action(session, machine)
        session.commit()
    except (MachineError, PunchRefusedError) as err:
        session.rollback()
        return page(request, session, err.key)
return RedirectResponse(MACHINES, status_code=303)
```

- `commit` garde tous les changements d'un coup.
- `rollback` les annule tous. Il n'y a jamais de moitié de travail enregistrée.
- La redirection `303` fait redemander la page : actualiser le navigateur ne renvoie pas le formulaire.

**5. Le métier.** `break_down` (`breakdowns.py`) note la panne, arrête le lot en cours sur cette machine et retire du plan les cartes qui comptaient sur elle. Ce fichier ne connaît ni le navigateur ni le HTML. C'est pour cela que l'assistant peut l'appeler aussi.

**6. Le journal.** Chaque changement ajoute une ligne avec `record_event` (`events.py`). Le journal ne se modifie jamais, et la base elle-même le refuse.

**7. Le retour.** La page est redessinée avec l'état à jour, et le bouton devient « Elle remarche ».

Presque tous les écrans suivent ce même chemin. Qui en comprend un comprend les autres.

## 5. Les écrans : Python, gabarit et textes

Un écran est fait de trois morceaux :
- **`web_….py`** prépare les données dans un dictionnaire, souvent nommé `ctx` (le contexte) ;
- **`templates/….html`** les affiche, avec **Jinja** ;
- **`locales/fr.json`** contient les phrases.

Dans un gabarit Jinja :

| Écriture | Sens |
|---|---|
| `{{ m.name }}` | affiche une valeur |
| `{% if error %} … {% endif %}` | affiche seulement si c'est vrai |
| `{% for m in list %} … {% endfor %}` | répète pour chaque élément |
| `{% extends "base.html" %}` | part de la page commune (menu, style) |
| `{% include "_nav.html" %}` | insère un morceau ; ces fichiers commencent par `_` |
| `{{ t("machine.add") }}` | affiche le texte de cette clé, pris dans `fr.json` |

Aucune phrase n'est écrite directement dans le code ou les gabarits : tout passe par `t(…)`, ou par `translate(…)` en Python.

Quelques attributs `hx-…` viennent de **htmx**, une petite bibliothèque qui met à jour un bout de page sans tout recharger. `static/atelier.js` ajoute de petits gestes, comme le pavé de touches du pointage.

Au démarrage, `create_app` (`main.py`) assemble le tout : il lit les réglages, prépare la connexion à la base, puis appelle la fonction `register` de chaque fichier `web_*.py`, qui déclare ses adresses.

## 6. La base de données

Chaque classe de `models.py` correspond à une table, et chaque attribut à une colonne. Extrait raccourci :

```python
class Machine(Base):
    __tablename__ = "machine"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    down_since: Mapped[datetime | None] = mapped_column(DateTime)
```

`down_since` peut être vide : vide, la machine marche ; remplie, elle est en panne depuis cette heure.

C'est **SQLAlchemy** qui traduit entre Python et SQL :

```python
session.query(Machine).filter_by(active=True).order_by(Machine.name, Machine.id).all()
```

se lit « les machines actives, triées par nom ».

La **session** est le cahier de brouillon des changements :
- `session.add(objet)` : à enregistrer ;
- `session.flush()` : envoie le brouillon à la base, encore annulable ; utile pour obtenir le numéro d'une nouvelle ligne ;
- `session.commit()` : garde pour de bon ;
- `session.rollback()` : jette le brouillon.

Dans ce projet, le métier fait des `flush`, et l'écran fait le `commit`.

**Changer une table demande une migration** : un fichier numéroté de `migrations/versions/`, qui met à jour une base existante sans perdre ses données. `alembic upgrade head` applique celles qui manquent.

**Les états.** Une carte est `todo`, `in_progress`, `paused` ou `done`. `states.py` liste les passages permis ; tout autre passage lève une erreur.

**Les heures** sont enregistrées en UTC (l'heure universelle) et converties à l'heure de l'atelier seulement pour l'affichage. Tout est dans `clock.py`.

## 7. Le plan de travail

C'est le cœur du projet, dans `planning/`, sans aucune intelligence artificielle.

```mermaid
flowchart LR
    P["Photo de l'atelier<br/>build_snapshot"] --> C["Construire<br/>build_plan"]
    R["regles.txt"] --> L["Lire les règles<br/>parse_rules"] --> C
    C --> V["Vérifier<br/>verify"]
    V -->|une erreur| X[Plan refusé, jamais affiché]
    V -->|aucune erreur| D[Plan proposé à la propriétaire]
```

La fonction `plan_by_code` (`planning/service.py`) enchaîne ces étapes :

1. **La photo.** `build_snapshot` lit la base une fois : ouvrières, cartes, machines. La suite travaille sur cette photo, sans revenir à la base.
2. **Les règles.** `parse_rules` lit `regles.txt`, écrit en français. Une ligne inconnue est une erreur, jamais ignorée.
3. **La construction.** `build_plan` (`planner.py`) prend les cartes une à une : celle qui peut commencer le plus tôt et, à égalité, la plus prioritaire. Il la donne à l'ouvrière présente et compétente qui peut la commencer le plus tôt.
4. **La vérification.** `verify` (`verifier.py`) recontrôle tout sans faire confiance au constructeur : une absente, une compétence manquante, un lot oublié… Il renvoie la liste des erreurs ; vide, le plan est bon.
5. **La trace.** La photo, le plan et les erreurs vont au journal : on peut rejouer la vérification plus tard.

La propriétaire valide ensuite, ou refuse. La même photo et les mêmes règles donnent toujours le même plan.

`planner.py` est le fichier le plus difficile. Commencer par `rules.py`, puis `schemas.py`, puis `verifier.py`. Les classes de `schemas.py` utilisent **Pydantic**, qui, lui, vérifie les types en marche et refuse une donnée mal formée.

## 8. L'assistant

Le modèle ne touche jamais la base. Il reçoit une liste d'**outils**, c'est-à-dire de fonctions qu'il a le droit de demander. Le code les exécute et lui renvoie le résultat.

La boucle est dans `run_chat` (`chat/agent.py`). En résumé :

```text
répéter, 6 fois au plus :
    envoyer la conversation et la liste des outils au modèle
    s'il demande des outils : les exécuter, ajouter les résultats, recommencer
    sinon : sa phrase est la réponse, c'est fini
```

C'est cela, un **agent** : un modèle, des outils et une boucle.

Exemple, avec « la piqueuse 1 est en panne » :
1. `web_chat.py` enregistre le message et lance la boucle.
2. Le modèle demande `list_machines`, puis `propose_changes`.
3. `ChatToolbox` (`chat/tools.py`) contrôle la demande avec Pydantic.
4. `chat/changes.py` simule la panne avec les fonctions du métier, puis annule la simulation : `trial` (`db.py`) finit toujours par un `rollback`.
5. Une carte de confirmation montre les effets. Rien n'est enregistré avant le clic de la propriétaire.

Où regarder :

| Sujet | Fichier |
|---|---|
| Les consignes du modèle et ses outils | `chat/agent.py` |
| Ce que fait chaque outil | `chat/tools.py` |
| Les cartes de confirmation | `chat/service.py` |
| Le contrat commun à tous les modèles | `llm/port.py` |
| L'appel à Claude, puis aux modèles de secours | `llm/anthropic.py`, `llm/openai_compatible.py`, `llm/fallback.py` |

Modifier les consignes ou les outils peut changer le comportement du modèle : il faut alors relancer l'eval, une série de cas notés (`tools/eval/README.md`). Elle consomme du crédit.

## 9. Essayer soi-même

### Installer
Il faut Python 3.12 et Docker. Depuis le dossier du projet :

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows ; sous Linux ou macOS : source .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d postgres
alembic upgrade head
python -m atelier.starting_data --si-vide
```

Le dossier `.venv` est un **environnement virtuel** : les bibliothèques du projet y restent, à part du reste du poste.

Pour lancer le site, arrêter d'abord celui de Docker, qui occupe la même adresse :

```bash
docker compose stop atelier
uvicorn --factory atelier.main:create_app --reload
```

Puis ouvrir http://localhost:8000. Avec `--reload`, le serveur redémarre à chaque fichier Python enregistré.

### Jouer avec le code
Taper `python` dans le terminal ouvre une console, où chaque ligne s'exécute aussitôt. Après un bloc décalé, une ligne vide le termine. `exit()` ferme la console.

**Lire les règles :**

```python
from pathlib import Path
from atelier.planning.rules import parse_rules

texte = Path("src/atelier/planning/regles.txt").read_text("utf-8")
regles = parse_rules(texte)
regles
parse_rules(texte + "\nFaire au mieux.")
```

La dernière ligne échoue exprès, avec `RulesError` : la règle est inconnue.

**Construire un petit plan, sans base :** une ouvrière, deux lots, le second urgent.

```python
from datetime import date, datetime
from atelier.planning.planner import build_plan
from atelier.planning.schemas import CardView, Snapshot, WorkerView
from atelier.planning.verifier import verify


def lot(numero, urgent):
    return CardView(
        id=numero,
        kind="batch",
        order_id=numero,
        urgent=urgent,
        due_date=date(2027, 1, 20),
        variant="Bleu 48",
        operation="ASM",
        step=0,
        batch_number=1,
        quantity=10,
        status="todo",
        estimated_minutes=60,
    )


ouvriere = WorkerView(code="OUV1", present=True, operations=["ASM"], can_cut=False)
photo = Snapshot(
    at=datetime(2027, 1, 15, 8), workers=[ouvriere], cards=[lot(1, False), lot(2, True)]
)
plan = build_plan(photo, regles)
for a in plan.assignments:
    print(a.position, a.card_id, a.worker_code)

verify(photo, plan)
```

La carte 2, urgente, sort en premier, et `verify` renvoie `[]` : aucune erreur. Changer `present=True` en `present=False`, puis recommencer : le travail part dans `plan.unassigned`, avec sa raison.

**Lire la base de l'atelier :**

```python
from atelier.config import load_settings
from atelier.db import make_engine, make_session_factory
from atelier.models import Machine

fabrique = make_session_factory(make_engine(load_settings().database_url))
with fabrique() as session:
    for m in session.query(Machine).order_by(Machine.name):
        print(m.name, "en panne" if m.down_since else "en marche")
```

Sans `commit`, rien n'est modifié.

### Regarder l'intérieur d'une fonction
Écrire `breakpoint()` sur une ligne, puis refaire l'action : le programme s'y arrête dans le terminal. `p machine.name` affiche une valeur, `n` passe à la ligne suivante, `c` continue. Retirer la ligne ensuite.

## 10. Les tests

Un test prépare une situation, agit, puis vérifie avec `assert`. Celui-ci vient de `tests/test_machines.py` :

```python
def test_work_stops_only_when_every_machine_is_down(session: Session, ids: dict[str, int]) -> None:
    first, second = _add(session, "Finition 1", ids["FIN"]), _add(session, "F2", ids["FIN"])
    set_down(session, first, at=NOW, actor="owner")
    assert _blocked(session) == set()
    set_down(session, second, at=NOW, actor="owner")
    assert _blocked(session) == {ids["FIN1"], ids["FIN2"]}
    …
```

Une machine en panne sur deux : rien ne s'arrête. Les deux : les lots de finition attendent.

`session` et `ids` sont des **fixtures** : pytest voit leur nom dans les paramètres et les prépare avant le test. Les fixtures communes sont dans `tests/conftest.py`. Chaque test a sa propre base, jamais celle de l'atelier, et aucun n'appelle le vrai modèle.

```bash
pytest tests/test_machines.py            # un fichier
pytest tests/test_machines.py -k journal # les tests dont le nom contient « journal »
pytest -n auto                           # tout, en parallèle
ruff check .                             # erreurs courantes
ruff format --check .                    # mise en forme
```

Les tests sont aussi un bon mode d'emploi : pour savoir ce que fait une fonction, chercher son nom dans `tests/`.

## 11. Faire un premier changement

**Le plus simple : un texte.** Dans `locales/fr.json`, changer la valeur de `machine.add` (« Nouvelle machine »), enregistrer, puis actualiser l'écran « Machines ». Ne pas toucher à la clé, à gauche. Remettre ensuite le texte d'origine.

**Une règle de saisie.** Par exemple, refuser un nom de machine fait seulement de chiffres, comme « 12 » :
1. Lire `add_machine` dans `machines.py` : les autres refus y sont déjà.
2. Écrire d'abord le test, en s'inspirant de `test_refused_machines`, et le voir échouer.
3. Ajouter la condition, `if name.isdecimal():`, avec `raise MachineError("machine.error.name")`.
4. Relancer le test, puis `pytest tests/test_machines.py` et `ruff check .`.

C'est un exercice, pas une demande : ne pas le fusionner.

**Où intervenir, selon le besoin :**

| Je veux… | Je touche… |
|---|---|
| changer un texte | `locales/fr.json` |
| changer ce qu'un écran montre | son `web_….py` et son gabarit |
| changer une règle métier | le fichier du métier et son test |
| ajouter une colonne | `models.py` et une migration |
| changer une priorité du plan | `regles.txt`, et `rules.py` pour une phrase nouvelle, puis l'eval |

**Avant de proposer le changement :** une branche et une pull request par tâche, tests et `ruff` verts, choix nouveau noté dans `CHOIX.md`. Les règles complètes sont dans [`CLAUDE.md`](../CLAUDE.md).

## 12. Les pièges fréquents

- **`connection refused` au lancement ou aux tests :** la base n'est pas démarrée. `docker compose up -d postgres`.
- **`ModuleNotFoundError: atelier` :** l'environnement `.venv` n'est pas activé, ou `pip install -e ".[dev]"` n'a pas été fait.
- **`UndefinedTable` ou `UndefinedColumn` :** une migration manque. `alembic upgrade head`.
- **« Envoi refusé » dans le navigateur :** la page et l'envoi n'ont pas la même adresse. Toujours utiliser `localhost`, pas `127.0.0.1`.
- **`MissingTranslationError` :** la clé demandée n'est pas dans `fr.json`.
- **Un changement n'est pas gardé :** le `commit` manque.
- **`is None` et non `== None` :** `is` demande « est-ce le même objet ? », `==` « est-ce la même valeur ? ». Pour `None`, c'est toujours `is`.

## 13. Dans quel ordre lire le code

Du plus simple au plus difficile :
1. `i18n.py`, `clock.py` : courts, sans base.
2. `machines.py`, puis `web_machines.py` et `templates/machines.html` : un écran entier.
3. `models.py`, en survol, puis `states.py` et `events.py`.
4. `punching.py` : une vraie règle métier, avec ses refus.
5. `planning/rules.py`, `schemas.py`, `verifier.py`, puis `planner.py`.
6. `llm/port.py`, `chat/agent.py`, puis `chat/tools.py`.
7. `main.py` : tout s'assemble.

Pour aller plus loin, en dehors du dépôt : le [tutoriel officiel de Python en français](https://docs.python.org/fr/3/tutorial/), celui de [FastAPI](https://fastapi.tiangolo.com/fr/tutorial/) et celui de [SQLAlchemy](https://docs.sqlalchemy.org/en/20/tutorial/) (en anglais).
