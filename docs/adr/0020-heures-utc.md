# ADR 0020 : Heures stockées en UTC, affichées dans le fuseau de l'atelier

- **Statut :** Accepté
- **Date :** 2026-12-05
- **Complète :** ADR 0015, ADR 0019

## Contexte
Les pointages étaient enregistrés en heure locale du poste, les envois et le journal en UTC. Deux horloges dans la même base rendent les durées et les comparaisons fausses dès qu'on les croise, et l'heure du poste dépend de sa configuration (Docker, serveur hébergé). Décision de la porteuse du projet, 5 décembre 2026 : tout stocker en UTC, afficher en heure locale.

## Décision
- Toute date-heure est stockée en UTC, sans fuseau (`DateTime` naïf), y compris les pointages. Horloge par défaut : `atelier.clock.utc_now`.
- Le fuseau de l'atelier est un nom IANA lu dans `ATELIER_TIMEZONE`, par défaut `Africa/Tunis` ; nom invalide = refus de démarrer.
- Conversion seulement à l'affichage (`to_local`) et pour le jour de l'atelier (`workshop_day`) : la présence du jour suit le minuit de l'atelier, pas celui d'UTC.
- Nouvelle dépendance `tzdata` : base des fuseaux pour `zoneinfo`, absente de Windows.
- Les dates sans heure (échéance d'un ordre) restent des dates de l'atelier.

## Alternatives rejetées
- Heure locale partout : dépend du poste, ambiguë aux changements d'heure, incompatible avec le journal en UTC.
- Colonnes avec fuseau (`DateTime(timezone=True)`) : SQLite ne les garde pas ; à reconsidérer avec PostgreSQL.
- Fuseau de l'horloge du poste (`astimezone()` sans argument) : même dépendance au poste.
- Décalage fixe (UTC+1) : faux si l'atelier change de fuseau ou si l'heure d'été revient.

## Conséquences
- Aucune donnée à convertir au 5 décembre 2026 : aucune base locale n'existe, seulement des données fictives de test.
- Les tests donnent leurs heures en UTC ; les écrans affichent l'heure de l'atelier (09:00 pour 08:00 UTC).
- L'agent reçoit l'heure de l'atelier dans sa demande ; la photo tracée garde l'heure UTC.
