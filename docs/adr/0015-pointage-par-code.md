# ADR 0015 : Pointage par code tapé, sans QR ni coupons avant la démo

- **Statut :** Accepté
- **Date :** 2026-11-30
- **Remplace :** ADR 0005

## Contexte
L'ADR 0005 prévoyait badges, coupons scannés et fiches PDF. Avant la démo, il faut un parcours qui marche avec un seul poste et un clavier.

## Décision
- Chaque ouvrière tape son code personnel : arrivée, début et fin de lot, sortie et retour, départ.
- Le code d'ouvrière est opaque, sans donnée personnelle ; la correspondance code ↔ prénom reste en base locale et n'est jamais envoyée au modèle.
- Pas de QR, de lecteur, de coupons ni de PDF avant la démo. Documents imprimables : « s'il reste du temps ». QR et lecteur : après la démo.

## Alternatives rejetées
Coupons scannés par une assistante : ce rôle n'existe plus, et le matériel n'est pas nécessaire pour la démo.

## Conséquences
Les dépendances ReportLab et qrcode ne sont pas ajoutées pour l'instant.
