from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import config, db
from app.main import app

client = TestClient(app)
ADMIN = {"x-admin-code": "test"}
TABLES = ("events", "participants", "items", "uploads", "reports", "versions", "jobs")


def _event(name="Week-end"):
    r = client.post("/api/events", json={"name": name, "start_date": "2026-05-01", "end_date": "2026-05-03",
                                         "type": "weekend", "tone": ["drole"]}, headers=ADMIN)
    d = r.json()
    ev = db.one("SELECT id FROM events WHERE slug=?", d["slug"])
    return d["slug"], {"x-admin-token": d["admin_token"]}, ev["id"]


def _join(slug):
    r = client.post(f"/api/events/{slug}/join", json={"name": "Léa"})
    assert r.status_code == 200, r.text
    return {"x-participant-token": r.json()["token"]}


def _job(eid, kind="generate", status="queued"):
    db.insert("jobs", event_id=eid, kind=kind, status=status, created_at=db.now())


def _ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_trash_cuts_link():
    slug, h, _ = _event()
    hp = _join(slug)
    assert client.delete(f"/api/events/{slug}", headers=h).status_code == 200
    for headers in (h, hp):
        r = client.get(f"/api/events/{slug}", headers=headers)
        assert r.status_code == 404
        assert "Ce souvenir n'existe plus." in r.text
    assert client.post(f"/api/events/{slug}/join", json={"name": "Max"}).status_code == 404


def test_trash_requires_admin_token():
    slug, _, eid = _event()
    assert client.delete(f"/api/events/{slug}", headers={"x-admin-token": "faux"}).status_code in (401, 403)
    assert db.one("SELECT deleted_at FROM events WHERE id=?", eid)["deleted_at"] is None


def test_trash_refused_during_generation():
    slug, h, eid = _event()
    _job(eid)
    r = client.delete(f"/api/events/{slug}", headers=h)
    assert r.status_code == 409
    assert db.one("SELECT deleted_at FROM events WHERE id=?", eid)["deleted_at"] is None


def test_admin_list_shows_trash():
    slug, h, _ = _event("À la corbeille")
    client.delete(f"/api/events/{slug}", headers=h)
    e = next(e for e in client.get("/api/admin/events", headers=ADMIN).json() if e["slug"] == slug)
    assert e["deleted_at"]
    expected = (datetime.strptime(e["deleted_at"][:10], "%Y-%m-%d") + timedelta(days=30)).strftime("%Y-%m-%d")
    assert e["purge_on"] == expected
    live_slug, _, _ = _event("Actif")
    live = next(e for e in client.get("/api/admin/events", headers=ADMIN).json() if e["slug"] == live_slug)
    assert live["deleted_at"] is None and live["purge_on"] is None


def test_restore_keeps_everything():
    slug, h, eid = _event()
    hp = _join(slug)
    client.post(f"/api/events/{slug}/notes", json={"text": "Coucou"}, headers=hp)
    db.update("events", "id", eid, published_at=db.now())
    client.delete(f"/api/events/{slug}", headers=h)
    r = client.post(f"/api/admin/events/{slug}/restore", headers=ADMIN)
    assert r.status_code == 200, r.text
    ev = client.get(f"/api/events/{slug}", headers=h)
    assert ev.status_code == 200 and ev.json()["published"] is True
    assert db.one("SELECT COUNT(*) c FROM items WHERE event_id=?", eid)["c"] == 1


def test_hard_delete_only_from_trash():
    slug, _, eid = _event()
    r = client.delete(f"/api/admin/events/{slug}", headers=ADMIN)
    assert r.status_code == 409
    assert db.one("SELECT id FROM events WHERE id=?", eid)


def test_hard_delete_erases_rows_and_folder():
    slug, h, eid = _event()
    hp = _join(slug)
    client.post(f"/api/events/{slug}/notes", json={"text": "Coucou"}, headers=hp)
    db.report(eid)
    db.insert("versions", event_id=eid, label="v1", tone="drole", type="weekend", created_at=db.now())
    db.insert("uploads", id="up-x", event_id=eid, participant_id=1, kind="photo", size=1, captured_at=db.now(),
              created_at=db.now())
    _job(eid, status="done")
    folder = config.event_dir(eid)
    (folder / "raw").mkdir(parents=True, exist_ok=True)
    (folder / "raw" / "f.jpg").write_bytes(b"x")
    db.run("INSERT INTO presets (name, data, created_at) VALUES ('garde', '{}', ?)", db.now())
    tracks_before = db.one("SELECT COUNT(*) c FROM tracks")["c"]
    client.delete(f"/api/events/{slug}", headers=h)
    r = client.delete(f"/api/admin/events/{slug}", headers=ADMIN)
    assert r.status_code == 200, r.text
    for t in TABLES:
        col = "id" if t == "events" else "event_id"
        assert db.one(f"SELECT COUNT(*) c FROM {t} WHERE {col}=?", eid)["c"] == 0, t
    assert not folder.exists()
    assert db.one("SELECT COUNT(*) c FROM presets WHERE name='garde'")["c"] == 1
    assert db.one("SELECT COUNT(*) c FROM tracks")["c"] == tracks_before
    db.run("DELETE FROM presets WHERE name='garde'")


def test_hard_delete_refused_with_pending_job():
    slug, h, eid = _event()
    client.delete(f"/api/events/{slug}", headers=h)
    _job(eid, kind="prepare")
    r = client.delete(f"/api/admin/events/{slug}", headers=ADMIN)
    assert r.status_code == 409
    assert db.one("SELECT id FROM events WHERE id=?", eid)


def test_upload_after_trash_404():
    slug, h, _ = _event()
    hp = _join(slug)
    client.delete(f"/api/events/{slug}", headers=h)
    r = client.post(f"/api/events/{slug}/uploads", json={"kind": "photo", "mime": "image/jpeg", "size": 10,
                                                         "client_id": "c-trash"}, headers=hp)
    assert r.status_code == 404


def test_chunk_upload_after_trash_404():
    slug, h, _ = _event()
    hp = _join(slug)
    r = client.post(f"/api/events/{slug}/uploads", json={"kind": "photo", "mime": "image/jpeg", "size": 4,
                                                         "client_id": "c-chunk"}, headers=hp)
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    client.delete(f"/api/events/{slug}", headers=h)
    r = client.put(f"/api/uploads/{uid}?offset=0", content=b"abcd", headers=hp)
    assert r.status_code == 404
    assert "Ce souvenir n'existe plus." in r.text


def test_hard_delete_aborts_if_restored_meanwhile():
    """La purge a lu sa liste, puis l'organisateur restaure avant l'effacement : rien ne doit disparaître."""
    from app import trash

    _, _, eid = _event("Restauré à temps")
    db.update("events", "id", eid, deleted_at=_ago(31))
    db.update("events", "id", eid, deleted_at=None)  # restauration entre la lecture et l'effacement
    assert trash.hard_delete(eid, older_than=_ago(30)) is False
    assert db.one("SELECT id FROM events WHERE id=?", eid)


def test_hard_delete_keeps_rows_if_folder_cannot_move(monkeypatch):
    import os

    from app import trash

    slug, h, eid = _event("Dossier bloqué")
    (config.event_dir(eid) / "raw").mkdir(parents=True, exist_ok=True)
    client.delete(f"/api/events/{slug}", headers=h)

    def boom(*a, **k):
        raise OSError("fichier ouvert")

    monkeypatch.setattr(os, "replace", boom)
    try:
        trash.hard_delete(eid)
    except OSError:
        pass
    assert db.one("SELECT id FROM events WHERE id=?", eid)


def test_new_event_never_inherits_old_folder():
    slug, h, eid = _event("Dernier créé")
    client.delete(f"/api/events/{slug}", headers=h)
    assert client.delete(f"/api/admin/events/{slug}", headers=ADMIN).status_code == 200
    stale = config.event_dir(eid) / "out" / "draft"  # recréé par une requête encore en vol
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "video.mp4").write_bytes(b"ancien film")
    _, _, new_id = _event("Nouveau")
    assert not (config.event_dir(new_id) / "out" / "draft" / "video.mp4").exists()


def test_purge_erases_old_trash():
    from app import worker

    old_slug, _, old_id = _event("Vieux")
    recent_slug, _, recent_id = _event("Récent")
    db.update("events", "id", old_id, deleted_at=_ago(31))
    db.update("events", "id", recent_id, deleted_at=_ago(29))
    worker.purge()
    assert db.one("SELECT id FROM events WHERE id=?", old_id) is None
    assert db.one("SELECT id FROM events WHERE id=?", recent_id)


def test_purge_skips_trash_with_pending_job():
    from app import worker

    _, _, eid = _event("Occupé")
    db.update("events", "id", eid, deleted_at=_ago(31))
    _job(eid, kind="prepare")
    worker.purge()
    assert db.one("SELECT id FROM events WHERE id=?", eid)
    db.run("UPDATE jobs SET status='done' WHERE event_id=?", eid)


def test_demo_not_reseeded_while_in_trash(monkeypatch):
    from app import demo

    monkeypatch.setattr(config, "DEMO_EVENT", True)
    demo.seed()
    demos = db.q("SELECT id FROM events WHERE is_demo=1")
    if not demos:  # pas de manifeste de démo dans cet environnement de test
        return
    db.update("events", "id", demos[0]["id"], deleted_at=db.now())
    demo.seed()
    assert db.one("SELECT COUNT(*) c FROM events WHERE is_demo=1")["c"] == 1
