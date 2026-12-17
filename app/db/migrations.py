"""Schema version check: the database must be at the migration head the code expects."""

from functools import cache
from pathlib import Path
from typing import Final

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

_ALEMBIC_INI: Final = Path(__file__).resolve().parents[2] / "alembic.ini"


class SchemaOutOfDateError(RuntimeError):
    pass


@cache
def expected_revision() -> str:
    head = ScriptDirectory.from_config(Config(_ALEMBIC_INI)).get_current_head()
    if head is None:  # pragma: no cover - the repository always ships migrations
        msg = "no Alembic head revision found"
        raise SchemaOutOfDateError(msg)
    return head


async def ensure_schema_current(engine: AsyncEngine) -> None:
    async with engine.connect() as connection:
        current = await connection.scalar(text("SELECT version_num FROM alembic_version"))
    if current != expected_revision():
        msg = "database schema is not at the expected migration head"
        raise SchemaOutOfDateError(msg)
