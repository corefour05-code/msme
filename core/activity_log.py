"""Append-only audit trail shown on the Activity Log page."""
from __future__ import annotations

from core import db


def log(action: str, username: str | None = None, application_id: int | None = None, details: str = "") -> None:
    db.execute(
        "INSERT INTO activity_log(ts,username,action,application_id,details) VALUES(?,?,?,?,?)",
        (db.now(), username or "system", action, application_id, details[:2000]),
    )


def fetch(application_id: int | None = None, username: str | None = None,
          action: str | None = None, q: str | None = None, limit: int = 500) -> list[dict]:
    sql = ("SELECT a.*, p.ref AS app_ref FROM activity_log a "
           "LEFT JOIN applications p ON p.id=a.application_id WHERE 1=1")
    params: list = []
    if application_id:
        sql += " AND a.application_id=?"
        params.append(application_id)
    if username:
        sql += " AND a.username=?"
        params.append(username)
    if action:
        sql += " AND a.action=?"
        params.append(action)
    if q:
        sql += " AND (a.details LIKE ? OR a.action LIKE ? OR a.username LIKE ?)"
        params += [f"%{q}%"] * 3
    sql += " ORDER BY a.id DESC LIMIT ?"
    params.append(limit)
    return db.query(sql, params)
