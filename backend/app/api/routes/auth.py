"""Registration and login happen in Supabase Auth (frontend, supabase-js).

The backend only verifies Supabase-issued tokens, so it never sees passwords.
"""
from fastapi import APIRouter

from app.api.deps import CurrentUser

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me")
def me(user: CurrentUser) -> dict:
    return {"id": str(user.id), "email": user.email, "timezone": user.timezone}
