"""Export and delete everything we hold about a user (PRD 14: privacy, data ownership).

Rows are found generically: every table with a `user_id`, plus `application_events` (via applications).
Shared `jobs` rows are public postings, not user data: the export includes the ones you reference, delete leaves them.
Secrets never leave: agent token hashes are excluded from the export.
"""
from datetime import date, datetime
import io
import json
from pathlib import Path
import shutil
import uuid
import zipfile

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base, utcnow
from app.models import User

EXCLUDE_COLUMNS = {"desktop_agents": {"token_hash"}}


def _owned_tables():
    for t in Base.metadata.sorted_tables:
        if t.name == "users":
            continue
        if "user_id" in t.c or t.name == "application_events":
            yield t


def _scope(t, uid):
    if t.name == "application_events":
        apps = Base.metadata.tables["applications"]
        return t.c.application_id.in_(select(apps.c.id).where(apps.c.user_id == uid))
    return t.c.user_id == uid


def _json(v):
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    return str(v)


def user_dir(uid: uuid.UUID) -> Path:
    root = Path(get_settings().storage_dir).resolve()
    d = (root / str(uid)).resolve()
    if root not in d.parents:
        raise ValueError("Invalid storage path")
    return d


def export_zip(db: Session, user: User) -> bytes:
    data: dict = {"exported_at": utcnow().isoformat(),
                  "user": {"id": str(user.id), "email": user.email, "timezone": user.timezone}}
    job_ids: set = set()
    for t in _owned_tables():
        skip = EXCLUDE_COLUMNS.get(t.name, set())
        rows = [{k: v for k, v in r._mapping.items() if k not in skip}
                for r in db.execute(select(t).where(_scope(t, user.id)))]
        data[t.name] = rows
        if "job_id" in t.c:
            job_ids.update(r["job_id"] for r in rows if r.get("job_id"))
    jobs = Base.metadata.tables["jobs"]
    data["jobs_referenced"] = [dict(r._mapping) for r in db.execute(select(jobs).where(jobs.c.id.in_(job_ids)))] \
        if job_ids else []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", json.dumps(data, default=_json, indent=2))
        d = user_dir(user.id)
        if d.is_dir():
            for p in sorted(d.rglob("*")):
                if p.is_file() and not p.is_symlink():
                    z.write(p, f"files/{p.relative_to(d).as_posix()}")
    return buf.getvalue()


def delete_account(db: Session, user: User) -> None:
    """Deletes rows child-first (explicit, so it also works where the database doesn't enforce cascades), then files."""
    for t in reversed(list(_owned_tables())):
        db.execute(delete(t).where(_scope(t, user.id)))
    db.execute(delete(User).where(User.id == user.id))
    db.commit()
    shutil.rmtree(user_dir(user.id), ignore_errors=True)
