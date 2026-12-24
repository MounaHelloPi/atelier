# Comparaison des deux démarches

**Résultats du 24 décembre 2026** : `docs/eval/comparaison-2026-12-24-1222.md`, trois journées par démarche, avec le planificateur corrigé (ADR 0047). Le premier essai, `…-1141.md`, date d'avant cette correction ; son avertissement « pas du même matin » était un défaut du script, corrigé depuis. L'atelier a changé depuis (base, assistant, règles) : une nouvelle mesure ne se compare pas à celles-ci.

Rejoue la même journée chargée (15 janvier 2027, 33 cartes ouvertes, 12 événements) avec le vrai modèle :
- **ancienne** : l'agent construit chaque plan. C'est le code du commit `7a0f3e5`, dernier `master` avant l'ADR 0038, copié dans un dossier temporaire ;
- **nouvelle** : le code construit chaque plan, l'agent traduit le texte libre. C'est le code de la branche en cours.

Base jetable pour chaque journée, effacée à la fin : PostgreSQL doit tourner (`docker compose up -d postgres`). L'ancienne version, elle, garde sa base d'alors, dans le dossier temporaire.

Hors CI : le script consomme du crédit API. Il lit la clé comme l'eval (`ANTHROPIC_API_KEY`, sinon le compte Windows) et ne l'affiche jamais.

```
python -m tools.comparaison --a-blanc       # vérifie le déroulé, aucun appel, chiffres fictifs
python -m tools.comparaison                 # une journée par démarche (0,91 $ le 24 décembre 2026)
python -m tools.comparaison --essais 3 --plafond 4   # trois journées par démarche, moyenne et écart (environ 2,70 $)
python -m tools.comparaison --plafond 1     # s'arrête avant l'appel suivant, une fois 1 $ dépensé (3 $ par défaut)
python -m tools.comparaison --seulement nouvelle
```

Le rapport va dans `docs/eval/comparaison-<date>.md`, avec les réponses de l'agent, et le relevé complet dans le `.json` du même nom.

## Seulement la planification
```
python -m tools.comparaison.plans --a-blanc              # vérifie le déroulé, aucun appel
python -m tools.comparaison.plans --essais 3 --plafond 2 # 13 situations, trois essais (environ 0,80 $)
```

Sans conversation : l'agent, puis le code, reçoivent exactement la même situation, et la même fonction note les deux plans. Rapport dans `docs/eval/planification-<date>.md`.
- **Petits cas** : les 9 cas de plan de l'eval (`tools/eval/cas`), avec leur attendu.
- **Atelier entier** : 4 moments de la journée chargée, 31 à 33 cartes (`situations.json`) : matin avec une absente, surjet arrêté, départ avec un lot en pause, sortie sans retour. Pas d'attendu écrit à la main : le vérificateur, les règles 1 et 2, et la fin estimée du travail.
- L'agent planificateur n'a pas changé depuis `7a0f3e5` : le script refuse de partir si sa consigne, ses outils, son effort ou ses règles changent.
- Le code donne toujours le même plan : ses trois essais le confirment, sans rien coûter. L'agent peut varier.
- Les 4 moments viennent d'une journée jouée avec le code : l'agent n'y serait pas arrivé par le même chemin, mais les deux partent du même point.
- Les 9 petits cas ont servi à régler les deux démarches : elles y sont proches de 100 %. La différence se lit surtout sur l'atelier entier.

## Ce qui est mesuré (journée entière)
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
