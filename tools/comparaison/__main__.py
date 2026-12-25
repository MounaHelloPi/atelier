"""`python -m tools.comparaison` : ancienne et nouvelle démarche, même journée, vrai modèle.

Mode d'emploi : tools/comparaison/README.md.
"""

import argparse
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from datetime import datetime
from io import TextIOWrapper
from pathlib import Path
from typing import Any

from atelier.config import load_settings
from atelier.pricing import cost, price_of
from tools.comparaison.day import NEW, OLD
from tools.comparaison.report import render, totals
from tools.scratch_database import scratch_database

ROOT = Path(__file__).resolve().parents[2]
# Dernier `master` où l'agent construisait tous les plans, juste avant l'ADR 0038 (PR 107 à 110).
OLD_COMMIT = "7a0f3e5"
REFERENCES = {
    "ancienne démarche": "2026-12-13-effort-medium",
    "nouvelle démarche": "lot-agent",
}


class MissingCommitError(RuntimeError):
    pass


def old_source(target: Path) -> Path:
    """Copie `src/` de l'ancienne version hors du dépôt : la branche en cours ne bouge pas."""
    found = subprocess.run(
        ["git", "archive", "--format=tar", OLD_COMMIT, "src"], cwd=ROOT, capture_output=True
    )
    if found.returncode:
        raise MissingCommitError(
            f"Commit {OLD_COMMIT} absent de ce dépôt. Lancer : git fetch origin master"
            " (avec --unshallow si le dépôt a été cloné sans son historique)."
        )
    with tarfile.open(fileobj=io.BytesIO(found.stdout)) as archive:
        archive.extractall(target, filter="data")
    return target / "src"


@contextmanager
def _scratch_url() -> Iterator[str]:
    with scratch_database() as engine:
        yield engine.url.render_as_string(hide_password=False)


def play(
    mode: str,
    source: Path,
    folder: Path,
    *,
    seed: int,
    model: str,
    budget: float,
    scripted: bool,
) -> dict[str, Any] | None:
    """Joue une journée dans un processus à part, sur une base neuve ; None si rien n'est relevé."""
    folder.mkdir(parents=True)
    if mode == OLD:  # cette version tourne sur SQLite, la nouvelle sur PostgreSQL seul
        database: AbstractContextManager[str] = nullcontext(
            f"sqlite:///{(folder / 'atelier.db').as_posix()}"
        )
    else:
        database = _scratch_url()
    output, config = folder / "releve.json", folder / "config.json"
    price = price_of(model)
    assert price is not None  # vérifié avant de lancer
    settings = {
        "mode": mode,
        "source": str(source),
        "output": str(output),
        "seed": seed,
        "scripted": scripted,
        "budget": budget,
        "run_id": uuid.uuid4().hex[:6],
        "prices": [price.input, price.output, price.cache_read, price.cache_write],
    }
    config.write_text(json.dumps(settings), encoding="utf-8")
    # Aucun réglage local de l'atelier : les deux versions partent des mêmes valeurs par défaut.
    env = {k: v for k, v in os.environ.items() if not k.startswith("ATELIER_")}
    env |= {
        "PYTHONPATH": os.pathsep.join([str(source), str(ROOT)]),
        "PYTHONUTF8": "1",
        "ATELIER_AGENT_MODEL": model,
    }
    if mode == OLD:  # réglages retirés depuis (ADR 0052)
        env |= {"ATELIER_DEMO_NOW": "2027-01-15T08:10", "ATELIER_AUTH": "desactivee"}
    with database as url:
        subprocess.run(
            [sys.executable, "-m", "tools.comparaison.day", str(config)],
            cwd=folder,
            env=env | {"DATABASE_URL": url},
        )
    if not output.is_file():
        return None
    day: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
    return day


def reference_lines(folder: Path = ROOT / "docs/eval") -> list[str]:
    """Evals réelles du dépôt : la note des consignes, à côté du coût de la journée."""
    lines = []
    for label, name in REFERENCES.items():
        path = folder / f"{name}.json"
        if not path.is_file():
            continue
        report = json.loads(path.read_text(encoding="utf-8"))
        cases = [c["runs"] for c in report["cases"]]
        good = sum(
            all(not (r["failures"] or r["forbidden"] or r["error"]) for r in runs) for runs in cases
        )
        runs = [r for case in cases for r in case]
        keys = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
        amount = cost(report["model"], *(sum(r.get(k, 0) for r in runs) for k in keys))
        price = "coût inconnu" if amount is None else f"environ {amount:.2f} $"
        lines.append(f"- {label} (`docs/eval/{name}.md`) : {good} cas sur {len(cases)}, {price}")
    if lines:
        lines.append("- Les cas ont changé entre les deux : leurs notes ne se comparent pas.")
    return lines


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("au moins 1")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.comparaison",
        description="Ancienne et nouvelle démarche sur la même journée",
    )
    parser.add_argument("--a-blanc", action="store_true", help="modèle simulé, aucun appel")
    parser.add_argument("--essais", type=_positive, default=1, help="journées par démarche")
    parser.add_argument("--plafond", type=float, default=3.0, help="dépense maximale, en dollars")
    parser.add_argument("--seulement", choices=(OLD, NEW), help="une seule des deux démarches")
    parser.add_argument("--sortie", type=Path, default=ROOT / "docs/eval")
    parser.add_argument("--nom", default=datetime.now().strftime("comparaison-%Y-%m-%d-%H%M"))
    args = parser.parse_args(argv)
    model = load_settings().agent_model
    if price_of(model) is None:
        parser.error(f"tarif inconnu pour {model} : l'ajouter dans src/atelier/pricing.py")
    output: Path = args.sortie.resolve()

    days: list[dict[str, Any]] = []
    left = args.plafond
    modes = [args.seulement] if args.seulement else [OLD, NEW]
    # Windows garde parfois un fichier ouvert un instant de plus : le ménage ne doit pas échouer.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        try:
            sources = {NEW: ROOT / "src"}
            if OLD in modes:
                sources[OLD] = old_source(Path(temp) / "ancien")
        except MissingCommitError as error:
            print(error, file=sys.stderr)
            return 2
        for attempt in range(1, args.essais + 1):
            for mode in modes:
                print(f"[{attempt}/{args.essais}] {mode} démarche", flush=True)
                day = play(
                    mode,
                    sources[mode],
                    Path(temp) / f"{mode}-{attempt}",
                    seed=attempt,
                    model=model,
                    budget=left,
                    scripted=args.a_blanc,
                )
                if day is None:
                    print("Journée sans relevé : voir l'erreur ci-dessus.", file=sys.stderr)
                    break
                days.append(day)
                left -= totals(day, model)["cost"]
                if day["error"]:
                    break
            else:
                continue
            break  # une panne ou le plafond : inutile de continuer à payer
    if not days:
        return 1

    text = render(days, model=model, scripted=args.a_blanc, references=reference_lines())
    print("\n" + text.split("## Réponses de l'agent")[0])
    if not args.a_blanc:
        output.mkdir(parents=True, exist_ok=True)
        (output / f"{args.nom}.md").write_text(text, encoding="utf-8", newline="\n")
        (output / f"{args.nom}.json").write_text(
            json.dumps({"model": model, "days": days}, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"Rapport : {output / args.nom}.md")
    finished = len(days) == args.essais * len(modes) and not any(d["error"] for d in days)
    return 0 if finished else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, TextIOWrapper):
            stream.reconfigure(encoding="utf-8")  # console Windows
    sys.exit(main())
