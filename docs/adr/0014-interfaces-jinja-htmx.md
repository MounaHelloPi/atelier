# ADR 0014 : Interfaces Jinja et HTMX seulement, textes traduisibles

- **Statut :** Accepté
- **Date :** 2026-11-30
- **Remplace :** ADR 0004

## Contexte
Le tableau de bord Streamlit était prévu pour un gérant distant. Ce rôle n'existe plus : la propriétaire est dans l'atelier.

## Décision
- Tous les écrans en pages serveur Jinja et HTMX (saisie, pointage, plan, grand écran, réglages). HTMX est servi depuis le dépôt, sans CDN.
- Aucun texte d'interface en dur : un catalogue JSON par langue (`src/atelier/locales/`), une fonction `t(clé)` dans les gabarits, clé absente = erreur ; français d'abord, arabe après la démo. Pas de Babel : pas de dépendance ni d'étape de compilation pour deux langues.

## Alternatives rejetées
- Streamlit pour le tableau de bord : seconde technologie sans utilisateur distinct.
- Application front séparée : complexité inutile.

## Conséquences
Une seule technologie d'interface. Le tableau de bord devient facultatif (« s'il reste du temps »).
