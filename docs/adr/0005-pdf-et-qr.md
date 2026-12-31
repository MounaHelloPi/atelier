# ADR 0005 : PDF avec ReportLab, QR avec qrcode, identifiants opaques

- **Statut :** Remplacé par 0015
- **Date :** 2026-11-23

## Contexte
Fiches de lot, coupons, badges et checklists sont imprimés. Un seul scanner QR 2D en mode clavier lit badges et coupons.

## Décision
ReportLab pour les PDF (déploiement simple), `qrcode` pour les QR. Identifiants opaques préfixés : B badge, L lot, O opération, Z zone. Aucune donnée personnelle dans un QR.

## Alternatives rejetées
WeasyPrint : installation plus difficile selon le système.

## Conséquences
La correspondance identifiant ↔ nom reste en base locale, jamais dans un QR ni envoyée à un agent.
