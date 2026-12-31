# Certification Claude Certified Architect – Foundations : couverture par le projet

Voir l'ADR 0010 (la suspension du code y est remplacée par l'ADR 0012). Ce document relie chaque domaine de l'examen aux étapes et tâches de `docs/planification.md`, et indique ce que le projet ne couvre pas. Les domaines non couverts se travaillent dans des exercices séparés, hors de ce dépôt. On n'ajoute rien à l'architecture pour l'examen.

> **Correspondance non vérifiée.** Je n'ai pas pu consulter le guide officiel de l'examen. Les thèmes de chaque domaine sont déduits de leur intitulé et de la pondération fournie, pas de la liste officielle. Il faudra les vérifier un par un contre le guide avant de commencer les révisions, après la démo, puis retirer cet avertissement.

Couverture : **couvert** (une tâche le traite) · **partiel** · **non couvert** (exercice hors dépôt). Les termes anglais en italique sont ceux de l'examen et de la documentation Anthropic.

## 1. Architecture agentique et orchestration (27 %)
| Thème | Couverture | Où |
|---|---|---|
| Agent unique avec appel d'outils (SDK direct) | couvert | Tâches 1.6 et 3.4 ; ADR 0013 |
| Partage entre code déterministe et agent : le code planifie, l'agent traduit | couvert | Étape 7 ; ADR 0038 et 0039 |
| L'agent propose, l'humain décide | couvert | CLAUDE.md (invariants), ADR 0013 |
| Sortie du modèle vérifiée par du code avant affichage | couvert | Tâche 1.6 (vérificateur du plan) |
| Escalade et questions quand l'information manque | couvert | Tâche 2.3 (imprévus) |
| Découpage en plusieurs agents, orchestrateur | non couvert | Écarté (ADR 0013 : un seul agent) |
| Claude *Agent SDK*, sous-agents gérés par le SDK | non couvert | Exclu (ADR 0010, ADR 0013) |

## 2. Claude Code (20 %)
| Thème | Couverture | Où |
|---|---|---|
| CLAUDE.md, mémoire du projet | couvert | `CLAUDE.md` |
| Commandes de session (*skills*) | couvert | `/jalon`, `/tache`, `/nouvel-adr`, `/revue` |
| Sous-agent spécialisé | couvert | `reviewer` |
| Permissions (autoriser, interdire) | couvert | `.claude/settings.json` |
| Worktrees, une branche et une PR par tâche | couvert | CLAUDE.md (règles de travail), ADR 0012 |
| Intégration continue | couvert | ADR 0011 |
| Automatismes sur événements (*hooks*) | non couvert | Exclu (ADR 0010) |
| Serveurs MCP dans Claude Code | non couvert | Exclu (ADR 0010) |
| Mode non interactif | non couvert | Non prévu |

## 3. Ingénierie des consignes et sortie structurée (20 %)
| Thème | Couverture | Où |
|---|---|---|
| Sorties structurées validées par Pydantic | couvert | Tâche 1.6, ADR 0013 |
| Règles en langage naturel | couvert | Tâche 1.6 ; modifiées dans le dépôt (ADR 0024) |
| Jeu d'évaluation des consignes (*prompt eval*) | couvert | Étape 3 |
| Exemples dans la consigne (*few-shot*) | partiel | Possible dans l'étape 3, non imposé |
| Nouvel essai après un échec de validation | partiel | Tâche 1.6 (plan refusé), politique de nouvel essai à préciser |
| Traitement par lots (*Batch API*) | non couvert | Exclu (ADR 0010) |

## 4. Conception d'outils et MCP (18 %)
| Thème | Couverture | Où |
|---|---|---|
| Outils à droits limités, entrées et sorties typées | couvert | Tâche 1.6, ADR 0013 |
| Interdits par construction (payer, commander, publier…) | couvert | CLAUDE.md (invariants) |
| Données personnelles vers l'agent réduites | partiel | Ni code ni motif d'absence ; le prénom, fictif, part chez le fournisseur depuis l'ADR 0062 |
| Erreurs d'outil structurées | partiel | Tâche 1.1 (RFC 7807), côté API seulement |
| Serveur ou client MCP | non couvert | Exclu (ADR 0010) |

## 5. Gestion du contexte et fiabilité (15 %)
| Thème | Couverture | Où |
|---|---|---|
| Validation humaine, ancien plan suivi en attente | couvert | Tâche 1.6 |
| Repli quand le modèle est en panne | couvert | Étape 7 (plan et formulaires sans agent), tâche 3.4 (mode secours), modèle de secours (ADR 0063, pas encore essayé avec un vrai modèle) |
| Trace complète, journal en ajout seul, décisions rejouables | couvert | Tâches 1.1, 1.6 ; ADR 0016 |
| Idempotence et rejeu | couvert | Tâches 1.2, 1.8 ; ADR 0018 |
| Suivi des tokens, limite d'étapes | couvert | Tâche 1.6, ADR 0013 |
| Tests sans appel au vrai modèle | couvert | Tâche 1.6, ADR 0010 |
| Comparaison de modèles sur les mêmes cas | partiel | Après la démo, avec l'eval de l'étape 3 |
| Mise en cache des consignes (*prompt caching*) | couvert | 21 décembre 2026 : repère sur la consigne et repère automatique, tokens du cache tracés et chiffrés par l'eval (`docs/CHOIX.md`) |
| Contexte long, résumé, compaction | non couvert | Non prévu |

## Synthèse des lacunes (exercices hors dépôt)
- *Agent SDK*, multi-agent et orchestration (domaine 1).
- *Hooks*, MCP dans Claude Code, mode non interactif (domaine 2).
- *Batch API* (domaine 3).
- MCP, serveur et client (domaine 4).
- Gestion d'un contexte long (domaine 5).
