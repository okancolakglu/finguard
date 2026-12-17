"""Customer transfers: idempotent, race-safe, fraud-scored (ADR-0013, 0014, 0015, 0017)."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from typing import Any, Final

import structlog

from app.core import metrics
from app.core.clock import Clock
from app.core.config import Settings
from app.core.exceptions import (
    AccountNotActiveError,
    AccountNotFoundError,
    AmountLimitExceededError,
    DuplicateIdempotencyKeyError,
    IdempotencyKeyReusedError,
    InsufficientFundsError,
    SameAccountTransferError,
    TransferNotFoundError,
)
from app.core.money import format_money
from app.models.account import Account
from app.models.enums import (
    AccountStatus,
    FraudOutcome,
    Role,
    TransactionStatus,
    TransactionType,
)
from app.models.fraud_alert import FraudAlert
from app.models.transaction import Transaction
from app.models.user import User
from app.repositories.unit_of_work import UnitOfWork
from app.services.fraud.base import (
    DraftTransfer,
    FraudContext,
    FraudDecision,
    FraudEvaluator,
    LocationSignals,
)
from app.services.fraud.signals import LocationSignalCollector
from app.services.fraud.stats import record_completed_amount, snapshot_of
from app.services.idempotency import IdempotencyGuard, StoredResponse, request_fingerprint
from app.services.ledger import ensure_same_currency, post_double_entry

logger = structlog.get_logger(__name__)

# Every outcome (COMPLETED, FLAGGED, REJECTED) creates a transfer resource; the body's
# status tells them apart. Stored with the row and replayed verbatim.
TRANSFER_CREATED: Final = 201
FRAUD_REJECTED: Final = "FRAUD_REJECTED"
_STAFF_ROLES: Final = frozenset({Role.ANALYST, Role.ADMIN})
_STATUS_BY_DECISION: Final = {
    FraudOutcome.APPROVED: TransactionStatus.COMPLETED,
    FraudOutcome.FLAGGED: TransactionStatus.FLAGGED,
    FraudOutcome.REJECTED: TransactionStatus.REJECTED,
}

TransferRenderer = Callable[[Transaction], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class ClientContext:
    """Where the request came from: fraud signals, stored on the transaction."""

    location_country: str | None = None
    ip_address: IPv4Address | IPv6Address | None = None
    device_id: str | None = None


@dataclass(frozen=True, slots=True)
class TransferCommand:
    idempotency_key: str
    source_account_id: uuid.UUID
    destination_account_id: uuid.UUID
    amount: Decimal
    description: str | None = None
    context: ClientContext = ClientContext()

    def fingerprint(self) -> str:
        """Hash of the business payload only: client context headers may vary on retry."""
        return request_fingerprint(
            {
                "source_account_id": str(self.source_account_id),
                "destination_account_id": str(self.destination_account_id),
                "amount": format_money(self.amount),
                "description": self.description,
            }
        )


@dataclass(frozen=True, slots=True)
class TransferPorts:
    """Collaborators of the transfer use case, injected by the API layer."""

    fraud: FraudEvaluator
    signals: LocationSignalCollector
    guard: IdempotencyGuard
    render: TransferRenderer
    clock: Clock


@dataclass(frozen=True, slots=True)
class _Attempt:
    """One first execution of a request: who, what, when, and the pre-lock signals."""

    actor_id: uuid.UUID
    actor_role: Role
    command: TransferCommand
    request_hash: str
    now: datetime
    location: LocationSignals


@dataclass(frozen=True, slots=True)
class TransferOutcome:
    response: StoredResponse
    replayed: bool


@dataclass(frozen=True, slots=True)
class TransferPage:
    items: Sequence[Transaction]
    next_after: tuple[datetime, uuid.UUID] | None  # None on the last page


class TransferService:
    def __init__(self, uow: UnitOfWork, settings: Settings, ports: TransferPorts) -> None:
        self._uow = uow
        self._settings = settings
        self._fraud = ports.fraud
        self._signals = ports.signals
        self._guard = ports.guard
        self._render = ports.render
        self._clock = ports.clock

    # ------------------------------------------------------------ create

    async def create_transfer(self, actor: User, command: TransferCommand) -> TransferOutcome:
        actor_id, actor_role = actor.id, actor.role  # a rollback below expires ORM instances
        request_hash = command.fingerprint()
        lease = await self._guard.begin(actor_id, command.idempotency_key, request_hash)
        if isinstance(lease, StoredResponse):
            metrics.IDEMPOTENT_REPLAYS.inc()
            return TransferOutcome(lease, replayed=True)
        try:
            outcome = await self._execute_once(actor_id, actor_role, command, request_hash)
        except Exception:
            # Nothing was committed. End the transaction first: row locks must never be
            # held across a network call. Then free the key so the client may retry.
            await self._uow.rollback()
            await self._guard.abandon(lease)
            raise
        await self._guard.complete(lease, outcome.response)
        if outcome.replayed:
            metrics.IDEMPOTENT_REPLAYS.inc()
        return outcome

    async def _execute_once(
        self, actor_id: uuid.UUID, actor_role: Role, command: TransferCommand, request_hash: str
    ) -> TransferOutcome:
        """The database path: correct on its own, with or without Redis."""
        existing = await self._find_previous(actor_id, command)
        if existing is not None:
            return self._replay(existing, request_hash)
        # First execution: collect network signals now, while no row is locked (ADR-0017).
        now = self._clock()
        location = await self._signals.collect(
            actor_id, command.context.location_country, command.context.ip_address, now
        )
        attempt = _Attempt(actor_id, actor_role, command, request_hash, now, location)
        try:
            return await self._execute(attempt)
        except DuplicateIdempotencyKeyError:
            # A concurrent duplicate committed first (Redis down, flushed or lock expired):
            # the unique constraint stopped this one before any money moved.
            await self._uow.rollback()
            logger.info("idempotency_conflict_resolved_by_database", user_id=str(actor_id))
            winner = await self._find_previous(actor_id, command)
            if winner is None:  # pragma: no cover - the constraint just reported it
                raise
            return self._replay(winner, request_hash)

    async def _find_previous(
        self, actor_id: uuid.UUID, command: TransferCommand
    ) -> Transaction | None:
        return await self._uow.transactions.get_by_idempotency_key(
            actor_id, command.idempotency_key
        )

    @classmethod
    def _replay(cls, transaction: Transaction, request_hash: str) -> TransferOutcome:
        if transaction.request_hash != request_hash:
            raise IdempotencyKeyReusedError
        return TransferOutcome(cls._stored_response(transaction), replayed=True)

    @staticmethod
    def _stored_response(transaction: Transaction) -> StoredResponse:
        status, body = transaction.response_status, transaction.response_body
        if status is None or body is None:  # pragma: no cover - a CHECK constraint forbids it
            msg = "idempotent transaction without a stored response"
            raise RuntimeError(msg)
        return StoredResponse(status, body)

    async def _execute(self, attempt: _Attempt) -> TransferOutcome:
        actor_id, command, request_hash = attempt.actor_id, attempt.command, attempt.request_hash
        if command.source_account_id == command.destination_account_id:
            raise SameAccountTransferError
        if command.amount > self._settings.max_transfer_amount:
            raise AmountLimitExceededError
        source, destination = await self._lock_accounts(actor_id, command)
        # A duplicate that queued behind the winner's row locks sees its committed row
        # now; replay it instead of re-validating against the already-debited balance.
        winner = await self._find_previous(actor_id, command)
        if winner is not None:
            outcome = self._replay(winner, request_hash)
            await self._uow.rollback()  # release the row locks we queued for, right away
            return outcome
        self._validate(source, destination, command.amount)

        # Under the locks: only pre-collected signals, same-transaction reads, computation.
        decision = await self._fraud.evaluate(await self._fraud_context(attempt, source))
        transaction = self._new_transaction(attempt, source, decision)
        await self._uow.transactions.add(transaction)  # duplicate key fails here
        await self._apply(decision.decision, transaction, source, destination)
        await self._record_alerts(transaction, decision)
        await self._uow.commit()

        structlog.contextvars.bind_contextvars(transaction_id=str(transaction.id))
        _count_new_transfer(transaction, decision)
        logger.info(
            "transfer_processed",
            status=transaction.status,
            fraud_score=decision.score,
            rules=[result.code for result in decision.triggered],
        )
        return TransferOutcome(self._stored_response(transaction), replayed=False)

    async def _lock_accounts(
        self, actor_id: uuid.UUID, command: TransferCommand
    ) -> tuple[Account, Account]:
        """Lock both rows in one ``SELECT ... ORDER BY id FOR UPDATE`` (no deadlock)."""
        locked = {
            account.id: account
            for account in await self._uow.accounts.get_for_update_ordered(
                [command.source_account_id, command.destination_account_id]
            )
        }
        source = locked.get(command.source_account_id)
        destination = locked.get(command.destination_account_id)
        # 404, not 403, for someone else's source account: do not reveal it exists.
        if source is None or source.is_system or source.owner_id != actor_id:
            raise AccountNotFoundError("Source account not found.")
        if destination is None or destination.is_system:
            raise AccountNotFoundError("Destination account not found.")
        return source, destination

    @staticmethod
    def _validate(source: Account, destination: Account, amount: Decimal) -> None:
        """Runs with both rows locked, so the balance read here cannot change underneath."""
        if any(account.status is not AccountStatus.ACTIVE for account in (source, destination)):
            raise AccountNotActiveError
        ensure_same_currency(source.currency, destination)
        if amount > source.available_balance:
            raise InsufficientFundsError

    async def _fraud_context(self, attempt: _Attempt, source: Account) -> FraudContext:
        command = attempt.command
        stats = await self._uow.account_stats.get(source.id)
        return FraudContext(
            transfer=DraftTransfer(
                source_account_id=source.id,
                destination_account_id=command.destination_account_id,
                amount=command.amount,
                currency=source.currency,
            ),
            caller_id=attempt.actor_id,
            caller_role=attempt.actor_role,
            ip_address=command.context.ip_address,
            location_country=command.context.location_country,
            device_id=command.context.device_id,
            now=attempt.now,
            stats=snapshot_of(stats),
            location=attempt.location,
            data=self._uow.fraud_reads,
        )

    def _new_transaction(
        self, attempt: _Attempt, source: Account, decision: FraudDecision
    ) -> Transaction:
        command, now = attempt.command, attempt.now
        status = _STATUS_BY_DECISION[decision.decision]
        transaction = Transaction(
            # id and created_at are set here (not at flush) because the stored response
            # is rendered before the INSERT, in the same statement as the row.
            id=uuid.uuid4(),
            created_at=now,
            type=TransactionType.TRANSFER,
            status=status,
            amount=command.amount,
            currency=source.currency,
            source_account_id=command.source_account_id,
            destination_account_id=command.destination_account_id,
            initiated_by=attempt.actor_id,
            reference=command.description,
            completed_at=now if status is TransactionStatus.COMPLETED else None,
            failure_reason=FRAUD_REJECTED if status is TransactionStatus.REJECTED else None,
            fraud_score=decision.score,
            fraud_decision=decision.decision,
            fraud_evaluation=decision.as_json(),
            idempotency_key=command.idempotency_key,
            request_hash=attempt.request_hash,
            location_country=command.context.location_country,
            ip_address=command.context.ip_address,
            device_id=command.context.device_id,
        )
        transaction.response_status = TRANSFER_CREATED
        transaction.response_body = self._render(transaction)
        return transaction

    async def _apply(
        self,
        outcome: FraudOutcome,
        transaction: Transaction,
        source: Account,
        destination: Account,
    ) -> None:
        if outcome is FraudOutcome.APPROVED:
            await post_double_entry(self._uow, transaction, debit=source, credit=destination)
            stats = await self._uow.account_stats.get(source.id)
            if stats is not None:  # under the source lock, same transaction
                record_completed_amount(stats, transaction.amount)
        elif outcome is FraudOutcome.FLAGGED:
            # Reserve the funds; no ledger entries until an analyst approves (ADR-0018).
            source.held_amount += transaction.amount
        # REJECTED: the attempt is recorded, nothing moves.

    async def _record_alerts(self, transaction: Transaction, decision: FraudDecision) -> None:
        if decision.decision is FraudOutcome.APPROVED:
            return
        await self._uow.fraud_alerts.add_all(
            [
                FraudAlert(
                    transaction_id=transaction.id,
                    rule_code=result.code,
                    score=result.score,
                    details=result.details,
                    created_at=transaction.created_at,
                )
                for result in decision.triggered
            ]
        )

    # ------------------------------------------------------------ read

    async def get_transfer(self, actor: User, transfer_id: uuid.UUID) -> Transaction:
        transaction = await self._uow.transactions.get(transfer_id)
        if (
            transaction is None
            or transaction.type is not TransactionType.TRANSFER
            or (actor.role not in _STAFF_ROLES and transaction.initiated_by != actor.id)
        ):
            raise TransferNotFoundError
        return transaction

    async def list_transfers(
        self,
        actor: User,
        *,
        status: TransactionStatus | None,
        after: tuple[datetime, uuid.UUID] | None,
        limit: int,
    ) -> TransferPage:
        rows = await self._uow.transactions.list_transfers_page(
            actor.id, status=status, after=after, limit=limit + 1
        )
        items, has_more = rows[:limit], len(rows) > limit
        last = items[-1] if has_more else None
        return TransferPage(items, (last.created_at, last.id) if last else None)


def _count_new_transfer(transaction: Transaction, decision: FraudDecision) -> None:
    metrics.TRANSFERS.labels(status=transaction.status).inc()
    metrics.FRAUD_DECISIONS.labels(decision=decision.decision).inc()
    for result in decision.triggered:
        metrics.FRAUD_RULE_HITS.labels(rule=result.code).inc()
