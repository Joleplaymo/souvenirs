"""Corbeille : un souvenir à la corbeille a un lien coupé, se restaure pendant TRASH_DAYS jours, puis est effacé."""
import os
import shutil
import time
from datetime import datetime, timedelta

from . import config, db

TABLES = ("participants", "items", "uploads", "reports", "versions", "jobs")


def purge_on(deleted_at: str | None) -> str | None:
    if not deleted_at:
        return None
    return (datetime.strptime(deleted_at[:10], "%Y-%m-%d") + timedelta(days=config.TRASH_DAYS)).strftime("%Y-%m-%d")


def busy(event_id: int) -> bool:
    """Une tâche (préparation, génération…) en attente ou en cours écrirait encore dans le dossier."""
    return db.one("SELECT 1 FROM jobs WHERE event_id=? AND status IN ('queued','running') LIMIT 1", event_id) is not None


def set_aside(folder) -> object | None:
    """Renomme un dossier de souvenir pour qu'aucun souvenir futur portant le même numéro ne le reprenne."""
    if not folder.exists():
        return None
    aside = folder.with_name(f"{folder.name}.efface-{time.time_ns()}")
    os.replace(folder, aside)
    return aside


def hard_delete(event_id: int, older_than: str | None = None) -> bool:
    """Efface pour de bon un souvenir encore à la corbeille (depuis avant `older_than` si donné) et sans tâche
    en cours. Vérification et effacement des lignes dans une seule transaction : une restauration ou une tâche
    arrivée entre-temps l'emporte. Renvoie False si rien n'a été effacé. Préréglages et morceaux jamais touchés."""
    c = db.conn()
    c.execute("BEGIN IMMEDIATE")
    try:
        cond = " AND deleted_at < ?" if older_than else ""
        still = db.one(f"SELECT 1 FROM events WHERE id=? AND deleted_at IS NOT NULL{cond}",
                       event_id, *([older_than] if older_than else []))
        if not still or busy(event_id):
            c.execute("ROLLBACK")
            return False
        aside = set_aside(config.event_dir(event_id))  # échoue → exception → lignes gardées
        for t in TABLES:
            db.run(f"DELETE FROM {t} WHERE event_id=?", event_id)
        db.run("DELETE FROM events WHERE id=?", event_id)
        c.execute("COMMIT")
    except BaseException:
        c.execute("ROLLBACK")
        raise
    if aside:
        shutil.rmtree(aside, ignore_errors=True)
    return True
