# ADR 0069 : Les modèles gratuits de NVIDIA s'ajoutent aux secours

- **Statut :** Accepté
- **Date :** 2027-01-01
- **Complète :** ADR 0063 (relais gratuit) et ADR 0065 (modèle choisi à l'écran)

## Contexte
La porteuse du projet a demandé le 1er janvier 2027 d'ajouter les modèles gratuits de NVIDIA. Leur API parle le format déjà géré par l'atelier : une clé, prise sur build.nvidia.com, donne accès à tout le catalogue.

## Décision
- **Une fiche NVIDIA** dans `llm/providers.py`, avec la clé `ATELIER_NVIDIA_API_KEY`. Sans elle, rien ne change.
- **Trois modèles** dans « Paramètres ». Tous savent appeler des outils, d'après leur page chez NVIDIA :

| Modèle | Pourquoi |
|---|---|
| `nvidia/nemotron-3-ultra-550b-a55b` | par défaut : le français est dans ses langues déclarées |
| `z-ai/glm-5.3-flash` | successeur gratuit de GLM 5.3 |
| `moonshotai/kimi-k3.1-pro` | outils décrits dans sa page d'API ; des comptes signalent des erreurs 404 |

- **Dernier de la file :** Claude, Gemini, OpenRouter, puis NVIDIA. Un seul de ses modèles sert de relais ; les deux autres ne servent que s'ils sont choisis. `ATELIER_NVIDIA_MODEL` change celui du relais.
- **Effort de réflexion** envoyé seulement aux modèles qui acceptent nos niveaux : Kimi refuserait « medium ».

## Limites relevées le 1er janvier 2027
- Jusqu'à 40 appels par minute, selon le modèle et l'affluence. Aucune limite par jour publiée par NVIDIA ; un relevé de tiers donne 10 000.
- Compte développeur gratuit, sans carte, avec un numéro de téléphone à confirmer.
- **Essai et évaluation seulement :** les conditions interdisent l'usage réel et l'envoi de données personnelles. NVIDIA peut se servir du contenu pour améliorer ses modèles.
- Un modèle peut être retiré en quelques semaines : Kimi K3, Nemotron 3 Super et GLM 5.3 l'ont été en octobre 2026. Le relais passe alors au suivant.

Sources : [conditions d'essai](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf), [limite de 40 appels](https://forums.developer.nvidia.com/t/request-for-nvidia-nim-api-rate-limit-increase-40-200-rpm/369798.json), [Nemotron 3 Ultra](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b/modelcard), [GLM 5.3 Flash](https://build.nvidia.com/z-ai/glm-5-3-flash), [Kimi K3.1 Pro](https://build.nvidia.com/moonshotai/kimi-k3_1-pro/apireference), [retraits d'octobre](https://agentdeals.dev/vendor/nvidia-nim), [relevé de tiers](https://mvalentsev.github.io/awesome-free-ai-coding/providers/nvidia-nim/).

## Alternatives rejetées
- **Tout le catalogue :** il change chaque mois, et la plupart de ses modèles ne servent pas à un assistant en français.
- **Nemotron 3.5 Super :** plus récent, mais NVIDIA ne le déclare que pour l'anglais.
- **MiniMax M3.1 Flash :** sa page ne dit pas où arrive sa réflexion, qui pourrait s'afficher dans la réponse.

## Conséquences
- Aucun de ces modèles n'a été appelé pour de vrai, faute de clé : « pas encore vérifié » à l'écran jusqu'à une eval acceptée (`python -m tools.eval --secours nvidia`).
- Avant tout usage réel de l'atelier, retirer cette clé.
