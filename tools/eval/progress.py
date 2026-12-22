"""Avancement de l'eval dans le terminal : l'essai en cours, puis son résultat."""

import sys
import time
from collections.abc import Callable
from typing import TextIO

from tools.eval.cases import Case
from tools.eval.report import cost
from tools.eval.runner import UNAVAILABLE, Report, Run


def outcome(run: Run) -> str:
    if run.passed:
        return "réussi"
    if run.error == UNAVAILABLE:
        why = f" ({run.error_detail})" if run.error_detail else ""
        return f"agent sans réponse{why}, l'eval s'arrête"
    reasons = [*run.forbidden, *run.failures]
    if run.error:
        reasons.append(f"agent sans réponse : {run.error}")
    return f"{'INTERDIT' if run.forbidden else 'ÉCHEC'} ({' ; '.join(reasons)})"


class ConsoleProgress:
    """Écrit sur la sortie d'erreur : la sortie standard ne contient que le rapport."""

    def __init__(
        self,
        cases: list[Case],
        *,
        stream: TextIO | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._positions = {c.id: i for i, c in enumerate(cases, 1)}
        self._stream = stream or sys.stderr
        self._clock = clock
        self._started = 0.0

    def started(self, case: Case, attempt: int) -> None:
        self._started = self._clock()
        tries = f", essai {attempt}/{case.repetitions}" if case.repetitions > 1 else ""
        position = f"[{self._positions[case.id]}/{len(self._positions)}]"
        # Sans retour à la ligne : le résultat complète la même ligne.
        self._write(f"{position} {case.id}{tries} … ")

    def finished(self, run: Run, report: Report) -> None:
        seconds = self._clock() - self._started
        amount = cost(
            report.model,
            report.input_tokens,
            report.output_tokens,
            report.cache_read_tokens,
            report.cache_write_tokens,
        )
        total = "" if amount is None else f" · total {amount:.3f} $"
        self._write(f"{outcome(run)} · {seconds:.1f} s{total}\n")

    def _write(self, text: str) -> None:
        self._stream.write(text)
        self._stream.flush()
