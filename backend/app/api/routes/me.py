"""GET /api/me: who the backend thinks you are (the frontend uses it to check a session)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.auth import User, require_user

router = APIRouter(tags=["auth"])


class Me(BaseModel):
    id: str
    email: str | None


@router.get("/me", response_model=Me)
def me(user: User = Depends(require_user)) -> Me:
    return Me(id=user.id, email=user.email)
