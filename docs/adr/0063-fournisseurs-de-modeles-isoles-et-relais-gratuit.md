# ADR 0063 : Le métier ne connaît pas le fournisseur du modèle, et une API gratuite prend le relais de Claude

- **Statut :** Accepté ; partiellement remplacé par 0065
- **Date :** 2026-12-25
- **Remplace en partie :** ADR 0013 (SDK Anthropic appelé par la boucle de l'agent, pas de repli vers un autre modèle) et ADR 0062 (prénoms envoyés chez Anthropic seulement)

## Contexte
La boucle d'outils appelait directement le SDK Anthropic. Si Claude ne répond pas ou si le crédit est épuisé, l'assistant s'arrête et il reste les formulaires. La porteuse du projet a demandé le 25 décembre 2026 d'isoler le métier du fournisseur, puis d'ajouter des adaptateurs, pour avoir des API gratuites de secours.

## Décision
- **Un contrat, `llm/port.py` :** une demande (consigne, conversation, outils), une réponse (blocs, tokens, modèle qui a répondu), une erreur avec sa cause. `planning` et `chat` n'importent que lui ; un test le vérifie. La conversation garde la forme déjà écrite au journal.
- **Deux adaptateurs :** Anthropic, avec son SDK ; et le format « Chat Completions » d'OpenAI, parlé par la plupart des autres fournisseurs, en HTTP direct, sans dépendance nouvelle. Ajouter un fournisseur de ce format, c'est ajouter une fiche dans `llm/providers.py`.
- **Ordre :** Claude, puis Gemini (`gemini-3.5-flash-lite`), puis OpenRouter (`z-ai/glm-5.3:free`). Un secours ne sert que si sa clé est donnée (`ATELIER_GEMINI_API_KEY`, `ATELIER_OPENROUTER_API_KEY`) : sans elle, rien ne change et rien ne part ailleurs que chez Anthropic.
- **Relais :** à toute absence de réponse (crédit, clé, saturation, réseau, erreur). La demande en cours se termine avec le même modèle ; la suivante recommence par Claude. Un refus ou une réponse incomplète reste une réponse : pas de relais. Si personne ne répond, la cause affichée est celle de Claude.
- **Mêmes garde-fous :** les outils, Pydantic, le vérificateur et la validation par la propriétaire ne dépendent pas du modèle.
- **Traces :** le journal garde le modèle qui a répondu et ceux qui ont échoué avant ; le compteur montre le modèle.
- **Eval :** `python -m tools.eval --secours gemini` note le secours seul. À faire avant de donner sa clé à l'atelier. La demande envoyée à Claude n'a pas changé : son eval du 25 décembre reste valable.

## Offres gratuites comparées (relevé du 25 décembre 2026)
Une demande à l'assistant fait en général deux appels, d'environ 6 000 tokens et plus chacun.

| Offre | Limites gratuites | Retenue |
|---|---|---|
| Gemini, `gemini-3.5-flash-lite` | 15 appels par minute, 500 par jour (mesures de tiers : Google ne publie plus ces chiffres) | oui, en premier |
| Gemini, modèles Flash | 20 appels par jour | non : une dizaine de demandes |
| OpenRouter, modèles `:free` | 50 appels par jour | oui, en second |
| Groq | 8 000 tokens par minute | non : dépassé dès le deuxième appel |
| Cerebras | crédit de 5 $ valable 30 jours, carte demandée | non : pas une offre durable |
| Mistral | plus d'appels d'API avec l'offre gratuite | non |

Sources : [tarifs](https://ai.google.dev/gemini-api/docs/pricing) et [conditions de Gemini](https://ai.google.dev/gemini-api/terms), [mesures des quotas Gemini](https://aiplug.work/en/blog/gemini-free-tier-limits), [OpenRouter](https://openrouter.ai/docs/faq), [Groq](https://console.groq.com/docs/rate-limits), [Cerebras](https://www.cerebras.ai/pricing), [Mistral](https://docs.mistral.ai/admin/billing-usage/usage-limits).

## Alternatives rejetées
- **LiteLLM ou LangChain :** une grosse dépendance pour deux formats ; déjà écarté par les ADR 0003 et 0013.
- **Un SDK par fournisseur :** une dépendance chacun, alors qu'un même format suffit.
- **Répartir les demandes selon leur difficulté :** ce n'est pas le besoin, et la qualité varierait sans raison visible.
- **Prendre la variable `GEMINI_API_KEY` si elle existe :** une clé posée pour un autre usage enverrait des données sans qu'on l'ait voulu.

## Conséquences
- **Données :** avec l'offre gratuite, Google peut réutiliser ce qu'il reçoit et le faire lire par des personnes, et demande de ne rien y envoyer de personnel. Les prénoms en font partie. Acceptable avec des données fictives seulement : avant tout usage réel, retirer les clés de secours ou passer à une offre payante.
- La qualité d'un modèle de secours n'est pas connue avant son eval.
- Les offres gratuites changent souvent : modèle réglable par `ATELIER_GEMINI_MODEL` et `ATELIER_OPENROUTER_MODEL`.
- Avec un relais configuré, Claude n'est retenté qu'une fois, au lieu de deux, avant de passer au suivant.
- Coût affiché d'un secours : 0 $. Faux si la clé vient d'un compte payant.
