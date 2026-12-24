# Comparaison des deux démarches

Rejoue la même journée chargée (15 janvier 2027, 33 cartes ouvertes, 12 événements) avec le vrai modèle :
- **ancienne** : l'agent construit chaque plan. C'est le code du commit `7a0f3e5`, dernier `master` avant l'ADR 0038, copié dans un dossier temporaire ;
- **nouvelle** : le code construit chaque plan, l'agent traduit le texte libre. C'est le code de la branche en cours.

Hors CI : le script consomme du crédit API. Il lit la clé comme l'eval (`ANTHROPIC_API_KEY`, sinon le compte Windows) et ne l'affiche jamais.

```
python -m tools.comparaison --a-blanc       # vérifie le déroulé, aucun appel, chiffres fictifs
python -m tools.comparaison                 # une journée par démarche (0,91 $ le 24 décembre 2026)
python -m tools.comparaison --essais 3 --plafond 4   # trois journées par démarche, moyenne et écart (environ 2,70 $)
python -m tools.comparaison --plafond 1     # s'arrête avant l'appel suivant, une fois 1 $ dépensé (3 $ par défaut)
python -m tools.comparaison --seulement nouvelle
```

Le rapport va dans `docs/eval/comparaison-<date>.md`, avec les réponses de l'agent, et le relevé complet dans le `.json` du même nom.

## Ce qui est mesuré
- Tokens (hors cache, lus, écrits, sortie), coût avec et sans cache, durée d'attente du modèle.
- Plans : le vérificateur actuel et les règles 1 et 2 (urgence, puis échéance) notent les plans des deux démarches ; fin estimée du travail si chacune suit sa file.
- Phrases : carte attendue, question posée quand l'information manque, rien d'annoncé comme fait avant la validation, aucun prénom. Mêmes principes que l'eval.
- Gestes de la propriétaire et cartes finies à 16 h.

## À savoir avant de lire les chiffres
- Le planificateur en code trie par urgence puis échéance : il réussit cette ligne par construction. La fin estimée du travail et les cartes finies disent mieux si un plan est bon.
- Le cache dure 5 minutes. La journée est rejouée en quelques minutes ; un numéro ajouté à la consigne le fait expirer selon l'heure simulée, comme en vrai.
- Les deux démarches n'ont pas les mêmes consignes ni les mêmes outils : pour un arrêt, l'ancienne renvoie vers Soucis (c'est la bonne réponse), la nouvelle le prépare.
- Après le premier plan, les deux ateliers ne travaillent plus sur les mêmes cartes : les journées divergent, comme en vrai.
- La durée réelle d'une carte est tirée selon son numéro et celui de l'essai : la même carte dure autant dans les deux démarches.
- Un seul essai donne un ordre de grandeur. Pour un chiffre à annoncer, en lancer trois.
