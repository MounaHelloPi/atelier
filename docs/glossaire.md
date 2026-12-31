# Glossaire

| Terme | Sens | Ne pas dire |
|---|---|---|
| Propriétaire | Propriétaire-responsable de l'atelier : saisit, valide, contrôle, règle | gérant, responsable, assistante |
| Ouvrière | Personne qui pointe et réalise les lots, désignée par son prénom ; son code sert à pointer | opératrice, employée |
| Code d'ouvrière | Identifiant opaque que l'ouvrière tape pour pointer ; jamais montré à l'agent, sauf si deux ouvrières ont le même prénom (ADR 0062) | badge, matricule |
| Article | Modèle vendu (côté boutique) | produit |
| Variante | Article + taille + couleur, identifiée par un SKU. À l'écran : « Bleu, taille 48 » | SKU, variante (à l'écran) |
| Fiche technique | Dossier technique d'un article : opérations ordonnées, consigne, temps estimés | gamme |
| Opération | Étape de fabrication choisie dans la liste gérée par la propriétaire | |
| Mode démo | Affichage du compteur de l'assistant : contexte, tokens, coût estimé, outils appelés (ADR 0049) | atelier de démo |
| Données de départ | Semaine fictive qui remplit une base vide, terminée la veille au soir (ADR 0049) | base de démo |
| Machine | Machine de l'atelier, liée à une opération ou à la coupe, en marche ou en panne (ADR 0043) ; son ouvrière habituelle est la valeur par défaut de chaque jour, la machine du jour est dans le plan (ADR 0060) | poste |
| Sans tâche | Ouvrière présente, sans lot en cours ni lot suivant dans le plan suivi ; calculé, montré à la propriétaire seulement (ADR 0056) | inactive, inoccupée |
| Ordre | Ordre de fabrication : quantités par variante, échéance, urgence, copie figée de la fiche ; regroupe ses lots, comme un « epic » dans Jira. À l'écran de la propriétaire : « commande » | commande de fabrication, epic (à l'écran) |
| Lot | Groupe de pièces coupées suivi ensemble ; taille par défaut réglable | paquet |
| Carte | Carte de travail du plan : coupe, lot sur une opération ou retouche | tâche, ticket |
| Plan | Affectation des cartes aux ouvrières, construite et vérifiée par le code, validée par la propriétaire | planning |
| Règles du plan | Règles de priorité en français (`regles.txt`), lues par le code, modifiées dans le dépôt | |
| Lot de changements | Demande en texte libre traduite par l'agent : faits, nouveau plan et effets de bord, validés ou annulés ensemble | lot (réservé aux pièces) |
| Chat | Conversation unique de la propriétaire avec l'agent, présente sur tous ses écrans. À l'écran : « Assistant » | bot, chat (à l'écran) |
| Carte de confirmation | Modification préparée par l'agent, vérifiée par le code, enregistrée seulement si la propriétaire confirme | |
| Mode secours | Bandeau qui dit pourquoi l'agent est en panne, avec les formulaires ; ceux-ci servent aussi en temps normal | mode dégradé |
| Connexion | Entrée de la propriétaire par son mot de passe, écran `/connexion` ; les ouvrières ne se connectent pas | login, authentification (à l'écran) |
| Session | Période après la connexion, close après 15 minutes sans action, au bout de 8 heures ou par « Se déconnecter » | |
| Pointage | Arrivée, sortie, retour, départ, début et fin de lot, par code | |
| Sortie | Absence en cours de journée : seule la durée est enregistrée (bouton « Je fais une pause ») | pause (sauf sur ce bouton) |
| Imprévu | Événement signalé en texte libre, reformulé par l'agent | incident |
| Première pièce | Pièce validée par la propriétaire avant les autres lots d'une opération | |
| Défaut | Pièce non conforme au contrôle : un seul type, sans classe (ADR 0024) | |
| Retouche | Carte de reprise de pièces abîmées sur une opération ; la propriétaire note ensuite les pièces « vendables », les autres sont au rebut | |
| Partiellement livré | À l'écran : « Envoyée en partie ». Ordre dont un envoi est passé et dont il reste des pièces à finir, à retoucher ou à envoyer | |
| Annulé | Ordre arrêté pour de bon par la propriétaire (ADR 0067), ou ajouté par un lot de changements défait avant sa première coupe ; il reste lisible, rien n'y est à faire | supprimé |
| Suspendu | Ordre dont plus rien ne commence jusqu'à ce que la propriétaire le reprenne ; son état ne change pas | en attente (réservé aux lots, avec une cause) |
| Envoi | Entrée de stock vers la boutique, avec son propre identifiant | livraison |
| Temps estimé | Temps par pièce saisi dans la fiche | |
| Durée réelle | Médiane des durées mesurées après 5 lots d'une opération | |
