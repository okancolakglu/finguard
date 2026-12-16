"""Domain enumerations shared by models, schemas and services."""

from enum import StrEnum


class Role(StrEnum):
    USER = "USER"
    ANALYST = "ANALYST"
    ADMIN = "ADMIN"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    FROZEN = "FROZEN"
    CLOSED = "CLOSED"


class Currency(StrEnum):
    """ISO 4217 codes the platform accepts. Adding one needs no migration."""

    TRY = "TRY"
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"


class TransactionType(StrEnum):
    TRANSFER = "TRANSFER"
    DEPOSIT = "DEPOSIT"


class TransactionStatus(StrEnum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FLAGGED = "FLAGGED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class LedgerDirection(StrEnum):
    DEBIT = "DEBIT"  # decreases the account balance
    CREDIT = "CREDIT"  # increases the account balance
