# ADR 0009 : Phase 0a avec données fictives, phase 0b avec valeurs mesurées

- **Statut :** Accepté
- **Date :** 2026-11-23

## Contexte
Le projet est construit à temps partiel avant son lancement ; l'atelier n'existe pas encore.

## Décision
Phase 0a : prototype complet avec valeurs fictives (régime 48 h, taux d'heures supplémentaires, temps standard) et données générées (`Faker`, graine fixe). Phase 0b : pilote réel, chronométrages, validations juridiques. Les valeurs fictives sont isolées dans un fichier de paramètres pour être remplacées sans toucher au code.

## Alternatives rejetées
Attendre le terrain pour construire : retarde tout.

## Conséquences
Aucune décision RH ni donnée personnelle réelle en phase 0a.
