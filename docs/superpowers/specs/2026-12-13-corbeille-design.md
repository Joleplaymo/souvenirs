# Design — corbeille des souvenirs

## Pourquoi
L'organisateur veut supprimer un souvenir entier (l'événement, son lien et tout son contenu) : des souvenirs de test, ou d'autres dont il n'a plus besoin. Aujourd'hui, l'appli ne sait supprimer qu'un ajout à la fois, et les fichiers bruts 90 jours après la publication.

## Objectifs
- Mettre un souvenir à la corbeille depuis ses réglages. Le lien ne marche plus pour personne.
- Le restaurer pendant 30 jours.
- Après 30 jours, l'effacer pour de bon : son dossier sur le serveur et toutes ses lignes en base.
- Pouvoir vider la corbeille tout de suite pour un souvenir (cas des tests).

## Non-objectifs
- Supprimer les copies déjà téléchargées par les participants (impossible).
- Supprimer les préréglages et les musiques ajoutées : ils sont communs à tous les souvenirs.
- Un bouton « Supprimer » dans la liste de l'accueil (la mise à la corbeille se fait depuis les réglages).

## Anti-objectifs
- Un souvenir effacé par un clic de travers.
- Un dossier effacé pendant qu'une génération écrit dedans.
- Un souvenir à la corbeille encore visible ou modifiable par son lien.

## Approches envisagées
| Option | Principe | Compromis |
|---|---|---|
| A · Définitive | Effacement immédiat, confirmation en tapant le nom | Simple, place libérée tout de suite ; irréversible |
| B · Corbeille 30 jours | Lien coupé, restaurable 30 jours, puis effacement automatique | Erreur rattrapable ; plus de code, place libérée plus tard |
| C · Archiver | Masquer de la liste seulement | Ne supprime rien : écarté |

**Choix de l'organisateur : B.** Ajout de Claude : « Supprimer définitivement » depuis la corbeille, pour libérer la place d'un souvenir de test sans attendre 30 jours.

## Décisions
- **Base :** nouvelle colonne `events.deleted_at` (migration).
- **Lien coupé :** `get_event` renvoie 404 « Ce souvenir n'existe plus. » pour un souvenir à la corbeille, sur toutes les routes (participant, organisateur, médias, téléchargements).
- **Mettre à la corbeille :** `DELETE /api/events/{slug}` avec le jeton organisateur. Refusé (409) si une génération est en attente ou en cours. Confirmation simple dans l'interface, puisque c'est récupérable.
- **Corbeille :** dans l'accueil, avec le code organisateur, une section « Corbeille » sous la liste des souvenirs : nom, date d'effacement définitif, boutons « Restaurer » et « Supprimer définitivement ». `GET /api/admin/events` renvoie aussi `deleted_at` et `purge_on`.
- **Restaurer :** `POST /api/admin/events/{slug}/restore` avec le code organisateur. Le souvenir revient tel quel (même lien, même contenu, même état de publication).
- **Supprimer définitivement :** `DELETE /api/admin/events/{slug}` avec le code organisateur, seulement pour un souvenir à la corbeille, refusé si une tâche le concerne encore. Confirmation par `confirm()` avec le nom du souvenir. Efface `DATA_DIR/events/<id>` et les lignes `events`, `participants`, `items`, `uploads`, `reports`, `versions`, `jobs` de ce souvenir.
- **Effacement automatique :** la purge quotidienne du worker efface définitivement les souvenirs à la corbeille depuis plus de `TRASH_DAYS` jours (variable d'environnement, défaut 30).
- **Démo :** elle peut aller à la corbeille. Elle ne revient au redémarrage qu'après son effacement définitif, si la démo est activée.

## Écrans
Réglages du souvenir (organisateur), en bas de la carte :
```
[Mettre à la corbeille]
→ « Mettre « Week-end La Torche » à la corbeille ? Le lien ne marchera plus pour personne.
   Tu pourras le restaurer pendant 30 jours depuis l'accueil. »   [Annuler] [OK]
→ retour à l'accueil
```
Accueil (avec le code organisateur), sous la liste :
```
Corbeille
  Week-end test · effacé définitivement le 12 janvier   [Restaurer] [Supprimer définitivement]
```

## Laissé au développeur
- Le texte exact des messages, dans le ton de l'appli (tutoiement).
- Le style de la section Corbeille, aligné sur la liste existante.
