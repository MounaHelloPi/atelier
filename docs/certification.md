# Certification Claude Certified Architect – Foundations : couverture par le projet

Voir l'ADR 0010. Ce document relie chaque domaine de l'examen aux jalons et tâches de `docs/planification.md`, et indique ce que le projet ne couvre pas. Les domaines non couverts se travaillent dans des exercices séparés, hors de ce dépôt. On n'ajoute rien à l'architecture pour l'examen.

> **Correspondance non vérifiée.** Je n'ai pas pu consulter le guide officiel de l'examen. Les thèmes de chaque domaine sont déduits de leur intitulé et de la pondération fournie, pas de la liste officielle. Il faudra les vérifier un par un contre le guide avant de s'appuyer sur ce tableau.

Légende : ✔ couvert par une tâche · ◐ partiel · ✘ non couvert (exercice hors dépôt).

## 1. Architecture agentique et orchestration (27 %)
| Thème | Couverture | Où |
|---|---|---|
| Découpage en agents spécialisés | ✔ | SPEC §4 (sept agents) |
| L'agent propose, l'humain décide | ✔ | CLAUDE.md (invariants), ADR 0003 |
| Agent avec appel d'outils (SDK direct) | ✔ | J3 3.2, 3.3 |
| Orchestrateur qui coordonne plusieurs agents | ◐ | Prévu dans SPEC §4, mais aucune tâche ne le construit |
| Claude Agent SDK, sous-agents gérés par le SDK | ✘ | Exclu (ADR 0003, ADR 0010) |

## 2. Claude Code (20 %)
| Thème | Couverture | Où |
|---|---|---|
| CLAUDE.md, mémoire du projet | ✔ | `CLAUDE.md` |
| Commandes de session (skills) | ✔ | `/jalon`, `/tache`, `/nouvel-adr`, `/revue` |
| Sous-agent spécialisé | ✔ | `reviewer` |
| Permissions (allow/deny) | ✔ | `.claude/settings.json` |
| Worktrees, une branche par tâche | ✔ | CLAUDE.md (Git) |
| Hooks | ✘ | Exclu (ADR 0010) |
| Serveurs MCP dans Claude Code | ✘ | Exclu (ADR 0010) |
| Mode non interactif, CI | ✘ | Non prévu |

## 3. Prompt engineering et sortie structurée (20 %)
| Thème | Couverture | Où |
|---|---|---|
| Sorties structurées validées par Pydantic | ✔ | J3 3.2, ADR 0003 |
| Consignes d'agent testées sur des cas passés | ◐ | CLAUDE.md (invariants), J3 3.2 (scénarios rejouables), mais pas encore de jeu d'évaluation |
| Synthèse proposée à partir de données agrégées | ◐ | J4 4.3 (les calculs restent en code) |
| Exemples few-shot dans les consignes | ✘ | Non prévu dans les tâches |
| Nouvel essai après un échec de validation | ✘ | Non prévu dans les tâches |
| Traitement par lots (Batch API) | ✘ | Exclu (ADR 0010) |

## 4. Conception d'outils et MCP (18 %)
| Thème | Couverture | Où |
|---|---|---|
| Outils à droits limités, entrées et sorties typées | ✔ | J3 3.1, ADR 0003 |
| Interdits par construction (payer, commander, publier…) | ✔ | CLAUDE.md (invariants) |
| Aucune donnée personnelle vers l'agent | ✔ | ADR 0005, J1 1.1 |
| Erreurs d'outil structurées | ◐ | J0 0.7 (RFC 7807), côté API seulement |
| Serveur ou client MCP | ✘ | Exclu (ADR 0010) |

## 5. Gestion du contexte et fiabilité (15 %)
| Thème | Couverture | Où |
|---|---|---|
| Escalade vers un humain (pause d'étape, arbitrage du gérant) | ✔ | J3 3.4 |
| Trace complète, journal en ajout seul | ✔ | J0 0.3, 0.4, ADR 0006 |
| Idempotence, rejeu, rattrapage | ✔ | J5 5.3, 5.4 |
| Suivi du coût par appel (modèle, tokens) | ✔ | J3 3.5 |
| Tests sans appel au vrai modèle | ✔ | J3 3.2, ADR 0010 |
| Routage des modèles selon la tâche | ◐ | ADR 0003 (décidé, pas encore implémenté) |
| Mise en cache des prompts | ✘ | Non prévu |
| Contexte long, résumé, compaction | ✘ | Non prévu |

## Synthèse des lacunes (exercices hors dépôt)
- Agent SDK et orchestration multi-agent gérée (domaine 1).
- Hooks, MCP dans Claude Code, mode non interactif et CI (domaine 2).
- Few-shot, nouvel essai après échec de validation, Batch API (domaine 3).
- MCP, serveur et client (domaine 4).
- Mise en cache des prompts, gestion d'un contexte long (domaine 5).
