"""Store authenticated staff identities."""
from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class User(Base):
    """Represent an internal staff account."""
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('coordinator', 'procurement', 'manager')", name="ck_user_role"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(30))
    password_hash: Mapped[str] = mapped_column(String(255))
