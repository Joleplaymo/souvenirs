# Corbeille des souvenirs — plan d'implémentation

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Mettre un souvenir à la corbeille (lien coupé), le restaurer pendant 30 jours, le supprimer définitivement à la main ou automatiquement au bout de 30 jours.

**Architecture:** Une colonne `events.deleted_at`. `get_event` traite un souvenir à la corbeille comme introuvable, ce qui coupe toutes les routes d'un coup. Une fonction `trash.hard_delete(event_id)` efface le dossier et les lignes ; elle sert au bouton « Supprimer définitivement » et à la purge du worker.

**Tech Stack:** FastAPI + SQLite, React/Vite, Docker (tests).

**Spec:** `docs/superpowers/specs/2026-12-13-corbeille-design.md`

## Global Constraints

- Textes en français, avec le tutoiement.
- Délai : variable d'environnement `TRASH_DAYS`, défaut `30`.
- Message d'un souvenir à la corbeille : « Ce souvenir n'existe plus. » (404).
- Tables à effacer : `events`, `participants`, `items`, `uploads`, `reports`, `versions`, `jobs` ; dossier `config.event_dir(id)`. Jamais `presets` ni `tracks`.
- Tests : commande Docker du plan `2026-11-21-reglages-video-musique.md` (avec `MSYS_NO_PATHCONV=1`, `$(pwd -W)` et le montage `music`). Les 185 tests existants doivent rester verts. `npm run build` doit passer.

## Review Focus

- Un ajout en cours d'envoi au moment de la mise à la corbeille : l'envoi suivant est refusé (404), sans erreur 500 (test en tâche 1).
- Supprimer définitivement un souvenir qui n'est pas à la corbeille : refus 409, rien n'est effacé (test en tâche 1).
- Une tâche de préparation des médias encore en attente au moment de la suppression définitive : refus 409, pour que le worker ne recrée pas de fichiers orphelins (test en tâche 1).
- La démo à la corbeille : elle n'est pas recréée au redémarrage tant qu'elle y est (test en tâche 2).
- Restaurer un souvenir publié : le groupe retrouve la version publiée avec le même lien (test en tâche 1).

---

### Task 1: Corbeille côté serveur

**Files:**
- Modify: `backend/app/db.py` (`MIGRATIONS` + `("events", "deleted_at", "TEXT")`)
- Create: `backend/app/trash.py`
- Modify: `backend/app/main.py` (`get_event`, `list_events`, 3 routes)
- Test: `backend/tests/test_trash.py`

**Interfaces:**
- Produces: `trash.hard_delete(event_id: int) -> None` (efface le dossier puis les lignes des 7 tables) ; `trash.purge_on(deleted_at: str) -> str` (date `AAAA-MM-JJ` d'effacement automatique = `deleted_at` + `TRASH_DAYS`) ; `config.TRASH_DAYS: int`.
- Produces: `DELETE /api/events/{slug}` (`x-admin-token`) → `{"ok": true}` ; 409 « Une génération est en cours : attends qu'elle soit finie. » si `_active_job`. `POST /api/admin/events/{slug}/restore` et `DELETE /api/admin/events/{slug}` (`x-admin-code`, cherchent le souvenir **y compris** à la corbeille, 404 si absent ; le DELETE renvoie 409 si le souvenir n'est pas à la corbeille, ou si une tâche de n'importe quel type est `queued`/`running`). `GET /api/admin/events` renvoie tous les souvenirs avec `deleted_at` et `purge_on` (`null` hors corbeille).

- [ ] **Step 1: Write the failing tests** (client et `ADMIN` comme dans `test_api_presets.py`) :
  - `test_trash_cuts_link` : après `DELETE /api/events/{slug}`, `GET /api/events/{slug}` → 404 avec `"Ce souvenir n'existe plus."`, pour le jeton organisateur comme pour un participant ; `POST /join` → 404.
  - `test_trash_refused_during_generation` : un job `generate` `queued` → 409, `deleted_at` reste vide.
  - `test_admin_list_shows_trash` : le souvenir est listé avec `deleted_at` non vide et `purge_on` = date de suppression + 30 jours.
  - `test_restore_keeps_everything` : souvenir publié (`published_at` rempli à la main) avec un item ; après corbeille puis restauration, `GET /api/events/{slug}` → 200, `published` vrai, item toujours là, même slug.
  - `test_hard_delete_only_from_trash` : DELETE admin sur un souvenir actif → 409, rien n'est effacé.
  - `test_hard_delete_erases_rows_and_folder` : souvenir avec participant, item, rapport, version, job `done`, fichier dans `event_dir` ; mis à la corbeille puis supprimé → plus aucune ligne avec cet `event_id` dans les 7 tables, dossier absent ; un preset et un morceau existants sont toujours là.
  - `test_hard_delete_refused_with_pending_job` : job `prepare` (ou tout autre type) `queued` → 409.
  - `test_upload_after_trash_404` : `POST /api/events/{slug}/uploads` avec un jeton participant après la corbeille → 404.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** `get_event(slug)` : 404 « Événement introuvable… » si absent (inchangé), 404 « Ce souvenir n'existe plus. » si `deleted_at`. Les routes admin utilisent une requête directe sur `events`, pas `get_event`.
- [ ] **Step 4: Run** → PASS (tous les tests).
- [ ] **Step 5: Commit** `feat: corbeille des souvenirs (mise à la corbeille, restauration, suppression définitive)`

### Task 2: Effacement automatique après 30 jours

**Files:**
- Modify: `backend/app/worker.py` (`purge`)
- Test: `backend/tests/test_trash.py`

**Interfaces:**
- Consumes: `trash.hard_delete`, `config.TRASH_DAYS`.

- [ ] **Step 1: Write the failing tests** : `test_purge_erases_old_trash` (un souvenir à la corbeille depuis 31 jours est effacé par `worker.purge()`, un autre depuis 29 jours reste) ; `test_demo_not_reseeded_while_in_trash` (démo à la corbeille, `demo.seed()` ne crée pas de seconde démo).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** dans `purge()`, avant la purge des fichiers bruts, en sautant un souvenir qui a une tâche `queued`/`running` (il sera repris à la purge suivante). La purge des fichiers bruts ignore les souvenirs à la corbeille. **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `feat: effacement automatique des souvenirs restés 30 jours à la corbeille`

### Task 3: Écrans

**Files:**
- Modify: `frontend/src/Settings.jsx` (bouton en bas de la carte, organisateur seulement)
- Modify: `frontend/src/Home.jsx` (liste = souvenirs sans `deleted_at` ; section « Corbeille » si au moins un), `frontend/src/styles.css` si besoin
- Modify: `README.md` (corbeille, `TRASH_DAYS`)

« Mettre à la corbeille » : `confirm()` avec le texte de la spec (« Mettre « <nom> » à la corbeille ? Le lien ne marchera plus pour personne. Tu pourras le restaurer pendant 30 jours depuis l'accueil. »), puis `DELETE`, puis retour à `/`. Bouton désactivé pendant une génération (prop `disabled` déjà passée à `Settings`). Corbeille : une ligne par souvenir « <nom> · effacé définitivement le <date en toutes lettres> » + « Restaurer » + « Supprimer définitivement » (`confirm()` : « Supprimer définitivement « <nom> » ? Tout sera effacé : souvenirs, film, album, versions. C'est irréversible. »). Après chaque action, la liste est rechargée ; une erreur du serveur s'affiche sous la section.

- [ ] **Step 1:** `npm run build` → OK.
- [ ] **Step 2: Vérification dans le navigateur** (démo locale avec `docker-compose.override.yml` non commité, `ADMIN_CODE=test`) : créer un souvenir, le mettre à la corbeille, constater la page « Ce souvenir n'existe plus » sur son lien, le voir dans la Corbeille, le restaurer, le remettre à la corbeille, le supprimer définitivement ; vérifier l'affichage à 375 px.
- [ ] **Step 3: Commit** `feat: bouton corbeille dans les réglages et section Corbeille à l'accueil` ; pousser la branche, ouvrir la PR vers `main`.
