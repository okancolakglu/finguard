import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


class AuditLogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def record(
        self,
        *,
        actor_id: uuid.UUID | None,
        action: str,
        entity: str,
        entity_id: uuid.UUID,
        meta: dict[str, Any],
    ) -> None:
        """Stage an audit row in the current transaction (it commits with the change)."""
        self._session.add(
            AuditLog(
                actor_id=actor_id, action=action, entity=entity, entity_id=entity_id, meta=meta
            )
        )
        await self._session.flush()
