from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel

from app.api.deps import DB, CurrentUser
from app.services.account import service

router = APIRouter(tags=["account"])


class DeleteIn(BaseModel):
    confirm_email: str


@router.get("/account/export")
def export_data(db: DB, user: CurrentUser):
    return Response(service.export_zip(db, user), media_type="application/zip",
                    headers={"Content-Disposition": 'attachment; filename="ats-export.zip"', "Cache-Control": "no-store"})


@router.post("/account/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_data(body: DeleteIn, db: DB, user: CurrentUser):
    """Permanently deletes all your data here. Your sign-in account (Supabase Auth) is separate and stays."""
    if not user.email or body.confirm_email.strip().lower() != user.email.lower():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type your account email to confirm.")
    service.delete_account(db, user)
