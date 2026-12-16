"""Operational commands.

    python -m app.cli create-admin --email admin@example.org

The password is read from ADMIN_PASSWORD or prompted for; it is never a CLI argument
(arguments end up in shell history and process listings).
"""

import argparse
import asyncio
import getpass
import os
import sys
import uuid

from pydantic import ValidationError

from app.core.config import Settings, get_settings
from app.core.exceptions import DomainError
from app.core.resources import AppResources
from app.models.enums import Role
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.auth import RegisterRequest
from app.services.auth import AuthService


async def create_admin(settings: Settings, email: str, password: str) -> uuid.UUID:
    """Validate with the public registration rules and create an ADMIN user."""
    request = RegisterRequest(email=email, password=password)
    resources = AppResources.build(settings)
    try:
        async with resources.session_factory() as session:
            service = AuthService(UnitOfWork(session), settings)
            user = await service.register(request.email, request.password, role=Role.ADMIN)
            return user.id
    finally:
        await resources.close()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="create an ADMIN user")
    admin.add_argument("--email", required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    password = os.environ.get("ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    try:
        user_id = asyncio.run(create_admin(get_settings(), args.email, password))
    except (ValidationError, DomainError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return 1
    sys.stdout.write(f"created admin {user_id}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
