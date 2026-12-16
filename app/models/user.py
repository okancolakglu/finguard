from sqlalchemy import Enum, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin
from app.models.enums import Role


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # Stored normalized (lower-case) so the unique constraint is case-insensitive.
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="user_role"), default=Role.USER, server_default=Role.USER.value
    )
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"))

    def __repr__(self) -> str:  # never include the email (PII) or the hash
        return f"User(id={self.id}, role={self.role})"
