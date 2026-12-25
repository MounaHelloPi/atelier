"""Ce que le métier attend d'un modèle, quel que soit son fournisseur (ADR 0063).

La conversation est une liste de messages (`role`, `content`) ; `content` est un texte, ou une
liste de blocs : `text`, `tool_use` (`id`, `name`, `input`), `tool_result` (`tool_use_id`,
`content`, `is_error`). C'est la forme gardée au journal depuis le début : les anciennes traces
restent lisibles. Chaque adaptateur la traduit pour son fournisseur.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

# Cause affichée par le mode secours (`chat.outage.*`), la même pour tous les fournisseurs.
type Cause = Literal["no_key", "key_refused", "no_credit", "busy", "offline", "other"]
type Stop = Literal["end", "tool_use", "max_tokens", "refusal"]
type OnText = Callable[[str], None]


@dataclass(frozen=True, kw_only=True)
class Request:
    """Un appel au modèle. `timeout` en secondes ; None : la durée par défaut du fournisseur."""

    system: str
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]]
    effort: str
    max_tokens: int = 16000
    timeout: float | None = None


@dataclass(frozen=True, kw_only=True)
class Usage:
    """Tokens d'un appel. `input_tokens` : entrée lue sans cache (plein tarif)."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class Reply:
    content: list[dict[str, Any]]
    stop: Stop
    usage: Usage
    model: str  # celui qui a répondu, pour le journal et le coût
    failures: tuple["Failure", ...] = ()  # modèles essayés juste avant, sans réponse


@dataclass(frozen=True)
class Failure:
    """Un modèle qui n'a pas répondu. `detail` : erreur exacte, pour le journal et l'eval ;
    jamais montrée à la propriétaire."""

    model: str
    cause: Cause
    detail: str


@dataclass
class ModelError(Exception):
    """Aucune réponse. `cause` et `detail` : ceux du modèle principal, le premier essayé."""

    failures: list[Failure] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__(self.detail)

    @property
    def cause(self) -> Cause:
        return self.failures[0].cause

    @property
    def detail(self) -> str:
        return " | ".join(f.detail for f in self.failures)


class LanguageModel(Protocol):
    @property
    def name(self) -> str:
        """Modèle appelé en premier."""
        ...

    def complete(self, request: Request, on_text: OnText | None = None) -> Reply:
        """Lève `ModelError` sans réponse. `on_text` reçoit le texte de cet appel depuis son
        début, à chaque morceau ; il repart de zéro si un autre modèle prend le relais."""
        ...


def error_detail(error: Exception) -> str:
    return f"{type(error).__name__} : {' '.join(str(error).split())}"[:500]
