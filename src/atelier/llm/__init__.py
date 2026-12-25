"""Accès aux modèles de langage : un contrat (`port`), un adaptateur par fournisseur (ADR 0063).

Le métier (`planning`, `chat`) n'importe que `port`. Seul ce paquet connaît les fournisseurs.
"""
