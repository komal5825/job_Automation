"""Generate, store and list tailored resumes."""
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import Job, Resume, TailoredResume, User, UserJob
from app.services.matching.service import latest_match, load_context, _snapshot
from app.services.resume import storage
from app.services.tailoring.engine import tailor
from app.services.tailoring.render import to_docx, to_pdf

TAILORABLE = ("eligible", "needs_review", "resume_generated")


class NotTailorable(Exception):
    pass


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:40] or "resume"


def generate(db: Session, user: User, job: Job, uj: UserJob) -> TailoredResume:
    if uj.status not in TAILORABLE:
        raise NotTailorable(f"Only eligible jobs get a tailored resume (this one is {uj.status.replace('_', ' ')})")
    profile, _, _ = load_context(db, user)  # raises ProfileNotApproved
    snapshot = _snapshot(db, profile)
    t = tailor(snapshot, job.job_title, job.company_name, job.job_description)

    tid = uuid.uuid4()
    base = f"{_slug(snapshot.get('full_name') or 'Resume')}_{_slug(job.company_name)}_{tid.hex[:6]}"
    docx_rel = storage.save_file(user.id, f"{base}.docx", to_docx(t.content))
    pdf_rel = storage.save_file(user.id, f"{base}.pdf", to_pdf(t.content))
    master = db.scalar(select(Resume.id).where(Resume.user_id == user.id, Resume.is_master))
    match = latest_match(db, user.id, job.id)
    tr = TailoredResume(id=tid, user_id=user.id, job_id=job.id, source_resume_id=master,
                        match_id=match.id if match else None, profile_version=profile.profile_version,
                        generated_content=t.content, changes=t.changes, warnings=t.warnings,
                        generation_version=t.generator, docx_location=docx_rel, pdf_location=pdf_rel)
    db.add(tr)
    uj.status, uj.status_changed_at = "resume_generated", utcnow()
    db.flush()
    return tr


def tailor_eligible(db: Session, user: User, job_ids: list | None = None) -> int:
    q = (select(Job, UserJob).join(UserJob, UserJob.job_id == Job.id)
         .where(UserJob.user_id == user.id, UserJob.status == "eligible", Job.is_active))
    if job_ids is not None:
        q = q.where(Job.id.in_(job_ids))
    n = 0
    for job, uj in db.execute(q).all():
        generate(db, user, job, uj)
        n += 1
    db.commit()
    return n
