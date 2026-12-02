"""Authenticate staff and expose the current session."""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, current_user, verify_password
from app.models.user import User

router = APIRouter(prefix="/api/v1/auth", tags=["authentication"])


class Credentials(BaseModel):
    """Accept credentials for an existing staff account."""
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=72)


class Profile(BaseModel):
    """Expose only the public details of the signed-in user."""
    id: int
    email: str
    name: str
    role: str


class LoginResponse(BaseModel):
    """Return a bearer token alongside the authenticated identity."""
    access_token: str
    token_type: str = "bearer"
    user: Profile


def profile(user: User) -> Profile:
    """Map an internal account to its public representation."""
    return Profile(id=user.id, email=user.email, name=user.name, role=user.role)


@router.post("/login", response_model=LoginResponse, summary="Sign in")
def login(credentials: Credentials, response: Response, db: Annotated[Session, Depends(get_db)]) -> LoginResponse:
    """Check the password and issue a signed, expiring token."""
    user = db.scalar(select(User).where(User.email == credentials.email.strip().lower()))
    if not user or not verify_password(credentials.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(user)
    response.set_cookie("northstar_token", token, httponly=True, secure=settings.COOKIE_SECURE, samesite="strict", max_age=settings.TOKEN_MINUTES * 60, path="/")
    return LoginResponse(access_token=token, user=profile(user))


@router.get("/me", response_model=Profile, summary="Get the current user")
def me(user: Annotated[User, Depends(current_user)]) -> Profile:
    """Return the identity associated with the current token."""
    return profile(user)


@router.post("/logout", status_code=204, summary="Sign out")
def logout(response: Response) -> None:
    """Clear the browser's session cookie."""
    response.delete_cookie("northstar_token", path="/")
