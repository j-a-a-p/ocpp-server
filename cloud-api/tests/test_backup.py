"""The database backup: a manager downloads a snapshot of the database, nobody else does."""
import os
import re
import sqlite3

from routes import backup


def open_download(tmp_path, response) -> sqlite3.Connection:
    path = tmp_path / "downloaded.db"
    path.write_bytes(response.content)
    return sqlite3.connect(path)


def test_a_manager_downloads_a_snapshot_of_the_database(user, me, tmp_path):
    response = user.post("/backup/")

    assert response.status_code == 200
    assert re.search(r'filename="cloud-\d{8}-\d{6}\.db"', response.headers["content-disposition"])
    assert response.headers["cache-control"] == "no-store"
    snapshot = open_download(tmp_path, response)
    try:
        assert snapshot.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert snapshot.execute("SELECT email FROM residents WHERE id = ?", (me.id,)).fetchone() is not None
    finally:
        snapshot.close()


def test_the_snapshot_holds_what_was_saved_before_the_backup(user, make_resident, tmp_path):
    make_resident(email="anna@example.com", roles="resident")

    snapshot = open_download(tmp_path, user.post("/backup/"))
    try:
        assert snapshot.execute("SELECT COUNT(*) FROM residents WHERE email = 'anna@example.com'").fetchone()[0] == 1
    finally:
        snapshot.close()


def test_the_snapshot_is_removed_from_the_server_after_the_download(user, monkeypatch):
    paths = []
    original = backup.snapshot_database

    def record(source, path):
        paths.append(path)
        original(source, path)

    monkeypatch.setattr("routes.backup.snapshot_database", record)

    assert user.post("/backup/").status_code == 200

    assert len(paths) == 1
    assert not os.path.exists(paths[0])


def test_a_failing_backup_is_reported_and_leaves_no_file_behind(user, monkeypatch):
    paths = []

    def fail(source, path):
        paths.append(path)
        raise RuntimeError("disk full")

    monkeypatch.setattr("routes.backup.snapshot_database", fail)

    response = user.post("/backup/")

    assert response.status_code == 500
    assert response.json()["detail"] == "The backup could not be created."
    assert not os.path.exists(paths[0])


def test_a_resident_who_is_not_a_manager_cannot_download_a_backup(login_as, make_resident):
    anna = login_as(make_resident(email="anna@example.com", roles="resident"))

    assert anna.post("/backup/").status_code == 403


def test_downloading_a_backup_needs_a_login(client):
    assert client.post("/backup/").status_code == 401
