"""The database backup: a manager generates a consistent snapshot of the database and downloads it."""
import os
import sqlite3
import tempfile
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from dependencies import get_db_dependency, require_manager
from models import Resident

router = APIRouter(prefix="/backup", tags=["backup"])


def snapshot_database(source: sqlite3.Connection, path: str) -> None:
    """Copies the database to path with the SQLite backup API, which is safe while the API keeps writing.

    Raises RuntimeError when the copy is not a healthy database."""
    target = sqlite3.connect(path)
    try:
        source.backup(target)
        status = target.execute("PRAGMA integrity_check").fetchone()
    finally:
        target.close()
    if not status or status[0] != "ok":
        raise RuntimeError(f"integrity check failed: {status[0] if status else 'no result'}")


@router.post("/")
def create_backup(db: Session = Depends(get_db_dependency), _: Resident = Depends(require_manager)):
    """Generates a snapshot of the database and sends it as a download. Requires cookie-based authentication for management access."""
    descriptor, path = tempfile.mkstemp(prefix="cloud-backup-", suffix=".db")
    os.close(descriptor)
    try:
        snapshot_database(db.connection().connection.driver_connection, path)
    except Exception as error:
        os.remove(path)
        print(f"Database backup failed: {error}")
        raise HTTPException(status_code=500, detail="The backup could not be created.")
    filename = f"cloud-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    # The snapshot is removed from the server once it is sent.
    return FileResponse(
        path,
        media_type="application/vnd.sqlite3",
        filename=filename,
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(os.remove, path),
    )
