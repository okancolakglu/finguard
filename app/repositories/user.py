import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EmailAlreadyRegisteredError
from app.db.errors import violated_constraint
from app.models.user import User

_EMAIL_UNIQUE = "uq_users_email"


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, user_id: uuid.UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        return await self._session.scalar(select(User).where(User.email == email))

    async def add(self, user: User) -> User:
        self._session.add(user)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            # The unique constraint, not a prior SELECT, is the race-free duplicate check.
            if violated_constraint(exc) == _EMAIL_UNIQUE:
                raise EmailAlreadyRegisteredError from exc
            raise
        return user
