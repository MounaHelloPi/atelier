# ADR 0033 : L'atelier retrouve la clé de l'agent dans le compte Windows

- **Statut :** Proposé
- **Date :** 2026-12-13
- **Complète :** ADR 0017 (démo locale), règle « Données et secrets » de `CLAUDE.md`

## Contexte
La clé est enregistrée dans les variables d'environnement du compte Windows. Un programme lancé avant leur création, ou par un autre outil (application de bureau, terminal resté ouvert), ne la reçoit pas. L'atelier affichait alors « aucune clé API », alors que la clé existait. Ce défaut est revenu plusieurs fois. La porteuse du projet a demandé le 13 décembre 2026 qu'il soit corrigé une fois pour toutes.

## Décision
- La variable `ANTHROPIC_API_KEY` du processus gagne. **Définie mais vide, elle veut dire « sans agent », exprès** : essais, démonstration sans agent, tests.
- Absente, l'atelier lit sous Windows la variable du même nom dans le compte (`HKEY_CURRENT_USER\Environment`). Ailleurs, rien ne change.
- La valeur sert seulement à créer le client de l'agent. Elle n'est jamais écrite, journalisée ni affichée. L'eval (`tools/eval`) la cherche de la même façon.
- Les tests mettent la variable vide d'office (`tests/conftest.py`) : ils n'atteignent jamais la vraie clé.
- Docker ne voit pas le compte Windows : `tools/docker/demarrer.ps1` lui transmet la clé au lancement, sans l'écrire.

## Alternatives rejetées
- **Fichier `.env` obligatoire :** un fichier de plus qui contient le secret, et le piège du `.env.txt`.
- **Demander de relancer chaque terminal :** c'est ce qui échouait.
- **Lire la clé dans le gestionnaire d'identifiants Windows :** une dépendance de plus pour le même résultat.

## Conséquences
- Un serveur lancé avec `ANTHROPIC_API_KEY=` (vide) reste sans agent : c'est voulu.
- Sur un autre système que Windows, la clé doit être dans l'environnement du processus, comme avant.
