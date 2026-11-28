# Certification Claude Certified Architect – Foundations : couverture par le projet

Voir l'ADR 0010. Ce document relie chaque domaine de l'examen aux jalons et tâches de `docs/planification.md`, et indique ce que le projet ne couvre pas. Les domaines non couverts se travaillent dans des exercices séparés, hors de ce dépôt. On n'ajoute rien à l'architecture pour l'examen.

> **Correspondance non vérifiée.** Je n'ai pas pu consulter le guide officiel de l'examen. Les thèmes de chaque domaine sont déduits de leur intitulé et de la pondération fournie, pas de la liste officielle. Il faudra les vérifier un par un contre le guide avant de commencer les révisions, après la démo Rana, puis retirer cet avertissement.

Couverture : **couvert** (une tâche le traite) · **partiel** · **non couvert** (exercice hors dépôt). Les termes anglais en italique sont ceux de l'examen et de la documentation Anthropic.

## 1. Architecture agentique et orchestration (27 %)
| Thème | Couverture | Où |
|---|---|---|
| Découpage en agents spécialisés | couvert | SPEC §4 (sept agents) |
| L'agent propose, l'humain décide | couvert | CLAUDE.md (invariants), ADR 0003 |
| Agent avec appel d'outils (SDK direct) | couvert | J3 3.2, 3.3 |
| Orchestrateur qui coordonne plusieurs agents | partiel | Prévu dans SPEC §4, mais aucune tâche ne le construit |
| Claude *Agent SDK*, sous-agents gérés par le SDK | non couvert | Exclu (ADR 0003, ADR 0010) |

## 2. Claude Code (20 %)
| Thème | Couverture | Où |
|---|---|---|
| CLAUDE.md, mémoire du projet | couvert | `CLAUDE.md` |
| Commandes de session (*skills*) | couvert | `/jalon`, `/tache`, `/nouvel-adr`, `/revue` |
| Sous-agent spécialisé | couvert | `reviewer` |
| Permissions (autoriser, interdire) | couvert | `.claude/settings.json` |
| Worktrees, une branche par tâche | couvert | CLAUDE.md (Git) |
| Automatismes sur événements (*hooks*) | non couvert | Exclu (ADR 0010) |
| Serveurs MCP dans Claude Code | non couvert | Exclu (ADR 0010) |
| Mode non interactif, intégration continue | non couvert | Non prévu |

## 3. Ingénierie des consignes et sortie structurée (20 %)
| Thème | Couverture | Où |
|---|---|---|
| Sorties structurées validées par Pydantic | couvert | J3 3.2, ADR 0003 |
| Consignes d'agent testées sur des cas passés | partiel | CLAUDE.md (invariants), J3 3.2 (scénarios rejouables), mais pas encore de jeu d'évaluation |
| Synthèse proposée à partir de données agrégées | partiel | J4 4.3 (les calculs restent en code) |
| Exemples dans la consigne (*few-shot*) | non couvert | Non prévu dans les tâches |
| Nouvel essai après un échec de validation | non couvert | Non prévu dans les tâches |
| Traitement par lots (*Batch API*) | non couvert | Exclu (ADR 0010) |

## 4. Conception d'outils et MCP (18 %)
| Thème | Couverture | Où |
|---|---|---|
| Outils à droits limités, entrées et sorties typées | couvert | J3 3.1, ADR 0003 |
| Interdits par construction (payer, commander, publier…) | couvert | CLAUDE.md (invariants) |
| Aucune donnée personnelle vers l'agent | couvert | ADR 0003, ADR 0005, J1 1.1 |
| Erreurs d'outil structurées | partiel | J0 0.7 (RFC 7807), côté API seulement |
| Serveur ou client MCP | non couvert | Exclu (ADR 0010) |

## 5. Gestion du contexte et fiabilité (15 %)
| Thème | Couverture | Où |
|---|---|---|
| Escalade vers un humain (pause d'étape, arbitrage du gérant) | couvert | J3 3.4 |
| Trace complète, journal en ajout seul | couvert | J0 0.3, 0.4, ADR 0006 |
| Idempotence, rejeu, rattrapage | couvert | J5 5.3, 5.4 |
| Suivi du coût par appel (modèle, jetons) | couvert | J3 3.5 |
| Tests sans appel au vrai modèle | couvert | J3 3.2, ADR 0010 |
| Routage des modèles selon la tâche | partiel | ADR 0003 (décidé, pas encore implémenté) |
| Mise en cache des consignes (*prompt caching*) | non couvert | Non prévu |
| Contexte long, résumé, compaction | non couvert | Non prévu |

## Synthèse des lacunes (exercices hors dépôt)
- *Agent SDK* et orchestration multi-agent gérée (domaine 1).
- *Hooks*, MCP dans Claude Code, mode non interactif et intégration continue (domaine 2).
- Exemples dans la consigne (*few-shot*), nouvel essai après échec de validation, *Batch API* (domaine 3).
- MCP, serveur et client (domaine 4).
- Mise en cache des consignes, gestion d'un contexte long (domaine 5).
