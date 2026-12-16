"""Domain enumerations shared by models, schemas and services."""

from enum import StrEnum


class Role(StrEnum):
    USER = "USER"
    ANALYST = "ANALYST"
    ADMIN = "ADMIN"


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    FROZEN = "FROZEN"


class Currency(StrEnum):
    """ISO 4217 codes the platform accepts. Adding one needs no migration."""

    TRY = "TRY"
    USD = "USD"
    EUR = "EUR"
    GBP = "GBP"
