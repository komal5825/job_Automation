from fastapi import APIRouter, Query

from app.api.deps import DB, CurrentUser
from app.services.analytics import service as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/overview")
def overview(db: DB, user: CurrentUser) -> dict:
    return svc.overview(db, user)


@router.get("/daily")
def daily(db: DB, user: CurrentUser, days: int = Query(14, ge=1, le=90)) -> list[dict]:
    return svc.daily(db, user, days)


@router.get("/weekly")
def weekly(db: DB, user: CurrentUser, weeks: int = Query(8, ge=1, le=26)) -> list[dict]:
    return svc.weekly(db, user, weeks)


@router.get("/platforms")
def platforms(db: DB, user: CurrentUser) -> list[dict]:
    return svc.platforms(db, user)


@router.get("/companies")
def companies(db: DB, user: CurrentUser) -> list[dict]:
    return svc.companies(db, user)


@router.get("/match-distribution")
def match_distribution(db: DB, user: CurrentUser) -> dict:
    return svc.match_distribution(db, user)


@router.get("/failures")
def failures(db: DB, user: CurrentUser) -> list[dict]:
    return svc.failures(db, user)


@router.get("/responses")
def responses(db: DB, user: CurrentUser) -> dict:
    return svc.responses(db, user)
