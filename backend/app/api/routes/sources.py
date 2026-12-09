import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser
from app.models import Job, JobSource
from app.schemas.jobs import SourceIn, SourceOut, SourcePatch
from app.services.discovery import sources as src

router = APIRouter(prefix="/sources", tags=["sources"])


def _own(db, user, sid) -> JobSource:
    s = db.get(JobSource, sid)
    if s is None or s.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    return s


@router.get("", response_model=list[SourceOut])
def list_sources(db: DB, user: CurrentUser):
    out = []
    for s in db.scalars(select(JobSource).where(JobSource.user_id == user.id).order_by(JobSource.company_name)):
        n = db.scalar(select(func.count(Job.id)).where(Job.source == s.provider, Job.source_board == s.board_token,
                                                       Job.is_active))
        out.append(SourceOut.model_validate(s).model_copy(update={"open_jobs": n}))
    return out


@router.post("", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
def add_source(body: SourceIn, db: DB, user: CurrentUser):
    """Adds a company board after checking it exists, so typos fail now rather than at 9 AM."""
    token = body.board_token.strip().lower()
    exists = db.scalar(select(JobSource.id).where(JobSource.user_id == user.id, JobSource.provider == body.provider,
                                                  JobSource.board_token == token))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already follow this board")
    company = (body.company_name or token.replace("-", " ").title()).strip()
    try:
        with src.http_client() as client:
            jobs = src.FETCHERS[body.provider].fetch(client, token, company, body.region)
    except src.BoardNotFound as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except src.SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Couldn't reach {body.provider}: {exc}") from exc
    s = JobSource(user_id=user.id, provider=body.provider, board_token=token, company_name=company, region=body.region)
    db.add(s)
    db.commit()
    return SourceOut.model_validate(s).model_copy(update={"open_jobs": len(jobs)})


@router.patch("/{source_id}", response_model=SourceOut)
def patch_source(source_id: uuid.UUID, body: SourcePatch, db: DB, user: CurrentUser):
    s = _own(db, user, source_id)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(s, k, v)
    db.commit()
    return SourceOut.model_validate(s)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_source(source_id: uuid.UUID, db: DB, user: CurrentUser):
    db.delete(_own(db, user, source_id))
    db.commit()
