"""Corbeille : un souvenir à la corbeille a un lien coupé, se restaure pendant TRASH_DAYS jours, puis est effacé."""
import shutil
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


def hard_delete(event_id: int) -> None:
    """Efface pour de bon le dossier puis toutes les lignes du souvenir (jamais préréglages ni morceaux)."""
    shutil.rmtree(config.event_dir(event_id), ignore_errors=True)
    for t in TABLES:
        db.run(f"DELETE FROM {t} WHERE event_id=?", event_id)
    db.run("DELETE FROM events WHERE id=?", event_id)
