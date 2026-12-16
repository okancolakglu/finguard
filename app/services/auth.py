"""Registration, login and refresh-token rotation with reuse detection."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

import structlog

from app.core.config import Settings
from app.core.exceptions import InvalidCredentialsError, InvalidTokenError, RefreshTokenReuseError
from app.core.security import (
    burn_password_check,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    password_needs_rehash,
    verify_password,
)
from app.db.base import utcnow
from app.models.enums import Role
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    access_token: str
    expires_in: int
    refresh_token: str


class AuthService:
    def __init__(self, uow: UnitOfWork, settings: Settings) -> None:
        self._uow = uow
        self._settings = settings

    async def register(self, email: str, password: str, role: Role = Role.USER) -> User:
        user = User(email=email, password_hash=await hash_password(password), role=role)
        await self._uow.users.add(user)
        await self._uow.commit()
        logger.info("user_registered", user_id=str(user.id), role=user.role)
        return user

    async def login(self, email: str, password: str) -> IssuedTokens:
        user = await self._uow.users.get_by_email(email)
        if user is None:
            await burn_password_check(password)  # same latency as a wrong password
            raise InvalidCredentialsError
        if not await verify_password(user.password_hash, password) or not user.is_active:
            logger.info("login_failed", user_id=str(user.id))
            raise InvalidCredentialsError

        if password_needs_rehash(user.password_hash):
            user.password_hash = await hash_password(password)
        tokens, _ = await self._issue(user, family_id=uuid.uuid4())
        await self._uow.commit()
        logger.info("login_succeeded", user_id=str(user.id))
        return tokens

    async def refresh(self, raw_refresh_token: str) -> IssuedTokens:
        now = utcnow()
        stored = await self._uow.refresh_tokens.get_by_hash_for_update(
            hash_refresh_token(raw_refresh_token)
        )
        if stored is None:
            raise InvalidTokenError
        if stored.was_rotated:
            await self._revoke_family_after_reuse(stored)
        if stored.revoked_at is not None or stored.expires_at <= now:
            raise InvalidTokenError

        user = await self._uow.users.get(stored.user_id)
        if user is None or not user.is_active:
            raise InvalidTokenError

        tokens, successor = await self._issue(user, family_id=stored.family_id)
        stored.revoked_at = now
        stored.replaced_by_id = successor.id
        await self._uow.commit()
        return tokens

    async def logout(self, raw_refresh_token: str) -> None:
        """Revoke every token of this login. Unknown tokens are ignored (idempotent)."""
        stored = await self._uow.refresh_tokens.get_by_hash_for_update(
            hash_refresh_token(raw_refresh_token)
        )
        if stored is None:
            return
        await self._uow.refresh_tokens.revoke_family(stored.family_id, utcnow())
        await self._uow.commit()

    async def _revoke_family_after_reuse(self, stored: RefreshToken) -> None:
        # An already-rotated token came back: either the client or an attacker holds a
        # stolen copy. We cannot tell which, so the whole family dies. Commit before
        # raising, otherwise the request's rollback would undo the revocation.
        await self._uow.refresh_tokens.revoke_family(stored.family_id, utcnow())
        await self._uow.commit()
        logger.warning(
            "refresh_token_reuse_detected",
            user_id=str(stored.user_id),
            family_id=str(stored.family_id),
        )
        raise RefreshTokenReuseError

    async def _issue(self, user: User, family_id: uuid.UUID) -> tuple[IssuedTokens, RefreshToken]:
        """Create an access token and a persisted refresh token in ``family_id``."""
        now = utcnow()
        raw_refresh = generate_refresh_token()
        row = await self._uow.refresh_tokens.add(
            RefreshToken(
                user_id=user.id,
                family_id=family_id,
                token_hash=hash_refresh_token(raw_refresh),
                expires_at=now + timedelta(days=self._settings.refresh_token_ttl_days),
            )
        )
        access = create_access_token(user.id, self._settings, now)
        tokens = IssuedTokens(
            access_token=access.token, expires_in=access.expires_in, refresh_token=raw_refresh
        )
        return tokens, row
