import uuid
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser
from app.models import Job, JobSource
from app.schemas.jobs import SourceIn, SourceOut, SourcePatch, is_link
from app.core.config import get_settings
from app.services.discovery import apify, links, sources as src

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


def _add_search(body: SourceIn, db, user) -> SourceOut:
    """A job board search. Nothing is fetched here, because every fetch costs money."""
    if not get_settings().apify_token:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Job board search is off. Set APIFY_TOKEN in the backend .env and restart it.")
    if body.board_token not in apify.PLATFORMS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Choose one of: {', '.join(apify.PLATFORMS)}")
    token = f"{body.board_token}|{body.country}"
    mine = db.scalars(select(JobSource.board_token).where(JobSource.user_id == user.id,
                                                          JobSource.provider == "apify")).all()
    if token in mine:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already follow this board")
    if len(mine) >= apify.MAX_SOURCES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"You can have {apify.MAX_SOURCES} job board searches. Each one costs money.")
    s = JobSource(user_id=user.id, provider="apify", board_token=token, region="us",
                  company_name=body.company_name or f"{body.board_token} ({body.country})")
    db.add(s)
    db.commit()
    return SourceOut.model_validate(s).model_copy(update={"open_jobs": 0})


@router.post("", response_model=SourceOut, status_code=status.HTTP_201_CREATED)
def add_source(body: SourceIn, db: DB, user: CurrentUser):
    """Adds a company board after checking it exists, so typos fail now rather than at 9 AM."""
    if body.provider == "apify":
        return _add_search(body, db, user)
    provider, token, region = body.provider, body.board_token.lower(), body.region
    if is_link(body.board_token):  # the link decides provider and region, whatever the form says
        url = body.board_token if "://" in body.board_token else f"https://{body.board_token}"
        try:
            if links.is_job_portal(url):
                raise links.LinkError("LinkedIn, Naukri and Indeed don't allow apps to collect their jobs. "
                                      "Add the company's own careers page instead.")
            with src.http_client() as client:
                provider, token, region = links.resolve(client, url)
        except links.NoBoard as exc:
            if len(url) > 100:
                raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                    "That link is too long. Use the company's main careers page.") from exc
            provider, token, region = "website", url, "us"
        except links.LinkError as exc:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    exists = db.scalar(select(JobSource.id).where(JobSource.user_id == user.id, JobSource.provider == provider,
                                                  JobSource.board_token == token))
    if exists:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already follow this board")
    name = urlsplit(token).hostname.removeprefix("www.").split(".")[0] if provider == "website" else token
    company = (body.company_name or name.replace("-", " ").title()).strip()
    try:
        with src.http_client() as client:
            jobs = src.FETCHERS[provider].fetch(client, token, company, region)
    except src.BoardNotFound as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except src.SourceError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"Couldn't reach {provider}: {exc}") from exc
    s = JobSource(user_id=user.id, provider=provider, board_token=token, company_name=company, region=region)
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
