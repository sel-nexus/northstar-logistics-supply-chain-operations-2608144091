"""Issue and validate signed staff tokens."""
from datetime import datetime, timedelta, timezone
from typing import Annotated
import bcrypt
from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.models.user import User


def hash_password(password: str) -> str:
    """Hash a password for durable storage."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    """Check a supplied password without revealing its stored hash."""
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def create_access_token(user: User) -> str:
    """Sign a time-limited token identifying the staff member."""
    return jwt.encode({"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.TOKEN_MINUTES)}, settings.JWT_SECRET, algorithm="HS256")


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    """Reject absent, expired, forged and orphaned credentials."""
    auth = request.headers.get("Authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") else request.cookies.get("northstar_token", "")
    unauthorized = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required", headers={"WWW-Authenticate": "Bearer"})
    try:
        subject = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"]).get("sub")
        user_id = int(subject)
    except (JWTError, ValueError, TypeError):
        raise unauthorized
    user = db.get(User, user_id)
    if user is None:
        raise unauthorized
    return user
