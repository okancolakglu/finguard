import uuid

import structlog

from app.core.exceptions import SelfRoleChangeError, UserNotFoundError
from app.models.enums import Role
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork

logger = structlog.get_logger(__name__)


class UserService:
    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def change_role(self, actor: User, user_id: uuid.UUID, role: Role) -> User:
        if actor.id == user_id:
            raise SelfRoleChangeError  # prevents an admin from locking everyone out
        user = await self._uow.users.get(user_id)
        if user is None:
            raise UserNotFoundError
        previous, user.role = user.role, role
        await self._uow.commit()
        logger.info(
            "user_role_changed",
            actor_id=str(actor.id),
            user_id=str(user.id),
            previous_role=previous,
            new_role=role,
        )
        return user
