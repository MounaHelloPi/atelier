# ADR 0043 : Table des machines, une panne arrête un travail si aucune autre machine ne le fait

- **Statut :** Accepté ; partiellement remplacé par 0056 (ouvrière placée, rôle de l'agent)
- **Date :** 2026-12-23
- **Complète :** ADR 0026 (un blocage retient les cartes dans le plan)
- **Remplace en partie :** ADR 0024 et 0026 (« pas de table des machines »)

## Contexte
« Machine » était une simple cause de blocage, déclarée sur une opération entière (décision du 11 décembre 2026). Avec trois piqueuses, une panne n'arrête pourtant pas l'assemblage. La porteuse du projet a demandé des machines et a choisi la règle le 23 décembre 2026.

## Décision
- Une machine a un **nom** et **une opération**, ou la coupe. Elle est en marche ou en panne. Pas de modèle, d'entretien ni de réservation.
- **Une panne arrête une opération seulement si aucune autre machine en marche ne la fait.** Une opération sans machine notée n'est jamais arrêtée ainsi : un atelier qui n'en note aucune ne voit aucune différence.
- L'arrêt est **calculé**, pas enregistré : les cartes portent la cause « machine » (`blocked`), comme avant. Le planificateur, le vérificateur et l'agent ne changent pas.
- Un blocage déclaré garde la priorité ; il reste possible sur une opération ou un lot.
- Seule la propriétaire ajoute, retire ou change l'état d'une machine. L'agent ne le peut pas. Chaque changement est au journal.

## Alternatives rejetées
- **Ouvrir et fermer un blocage à chaque panne :** deux vérités à garder d'accord ; un blocage levé à la main contredirait la machine.
- **Compter les machines dans le plan** (deux ouvrières au plus sur deux surjeteuses) : un autre planificateur, hors de la demande.
- **Une machine pour plusieurs opérations :** pas demandé ; à revoir si l'atelier réel en a besoin.

## Conséquences
- Nouvelle table `machine` (migration 0016).
- Le plan suivi ne change pas tout seul : l'écran propose « Revoir le plan ».
- Le plan peut donner du travail à trois ouvrières sur deux machines : à la propriétaire de le voir.
- La simulation en ligne garde sa propre case « machine » : elle ne lit pas cette table.
