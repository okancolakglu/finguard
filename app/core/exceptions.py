"""Domain exception hierarchy.

Services raise these; they carry a stable machine-readable ``code`` but no HTTP
knowledge. The API layer (``app.api.errors``) maps each category to a status code.
Concrete errors subclass a category, e.g. ``InsufficientFundsError(BusinessRuleViolationError)``.
"""

from typing import ClassVar


class DomainError(Exception):
    code: ClassVar[str] = "domain_error"
    default_message: ClassVar[str] = "The request could not be processed."
    # Set when the client should retry later (the API layer sends Retry-After).
    retry_after_seconds: int | None = None

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class NotFoundError(DomainError):
    code = "not_found"
    default_message = "The requested resource was not found."


class ConflictError(DomainError):
    code = "conflict"
    default_message = "The request conflicts with the current state of the resource."


class BusinessRuleViolationError(DomainError):
    code = "business_rule_violation"
    default_message = "The request violates a business rule."


class AuthenticationError(DomainError):
    code = "authentication_failed"
    default_message = "Authentication failed."


class PermissionDeniedError(DomainError):
    code = "permission_denied"
    default_message = "You do not have permission to perform this action."


class ServiceUnavailableError(DomainError):
    code = "service_unavailable"
    default_message = "The service is temporarily unavailable."

    def __init__(self, retry_after_seconds: int, message: str | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class LockTimeoutError(ServiceUnavailableError):
    code = "lock_timeout"
    default_message = "The affected records are busy. Retry after the time in Retry-After."


class StatementTimeoutError(ServiceUnavailableError):
    code = "statement_timeout"
    default_message = "The request took too long. Retry after the time in Retry-After."


class TooManyRequestsError(DomainError):
    code = "too_many_requests"
    default_message = "Too many requests."

    def __init__(self, retry_after_seconds: int, message: str | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class LoginLockedOutError(TooManyRequestsError):
    # Same for existing and unknown emails: a lockout reveals nothing about accounts.
    code = "too_many_login_attempts"
    default_message = "Too many failed login attempts. Retry after the time in Retry-After."


class RateLimitExceededError(TooManyRequestsError):
    code = "rate_limit_exceeded"
    default_message = "Too many requests. Retry after the number of seconds in Retry-After."


# ---------------------------------------------------------------- authentication


class InvalidCredentialsError(AuthenticationError):
    # One message for unknown email and wrong password: no user enumeration.
    code = "invalid_credentials"
    default_message = "Invalid email or password."


class InvalidTokenError(AuthenticationError):
    code = "invalid_token"
    default_message = "The token is invalid or has expired."


class RefreshTokenReuseError(AuthenticationError):
    code = "refresh_token_reused"
    default_message = "Refresh token reuse detected; all sessions of this login were revoked."


# ---------------------------------------------------------------- users


class EmailAlreadyRegisteredError(ConflictError):
    code = "email_already_registered"
    default_message = "An account with this email already exists."


class UserNotFoundError(NotFoundError):
    code = "user_not_found"
    default_message = "User not found."


class SelfRoleChangeError(BusinessRuleViolationError):
    code = "cannot_change_own_role"
    default_message = "Administrators cannot change their own role."


# ---------------------------------------------------------------- accounts


class AccountNotFoundError(NotFoundError):
    code = "account_not_found"
    default_message = "Account not found."


class AccountAlreadyExistsError(ConflictError):
    code = "account_already_exists"
    default_message = "You already have an account in this currency."


class AccountNotActiveError(BusinessRuleViolationError):
    code = "account_not_active"
    default_message = "The account is not active (frozen or closed)."


class AmountLimitExceededError(BusinessRuleViolationError):
    code = "amount_exceeds_limit"
    default_message = "The amount exceeds the allowed maximum."


# ---------------------------------------------------------------- ledger


class CurrencyMismatchError(BusinessRuleViolationError):
    code = "currency_mismatch"
    default_message = "All accounts of a money movement must use the transaction currency."


# ---------------------------------------------------------------- transfers


class InsufficientFundsError(BusinessRuleViolationError):
    code = "insufficient_funds"
    default_message = "The available balance of the source account is too low."


class SameAccountTransferError(BusinessRuleViolationError):
    code = "same_account_transfer"
    default_message = "Source and destination accounts must differ."


class TransferNotFoundError(NotFoundError):
    code = "transfer_not_found"
    default_message = "Transfer not found."


# ---------------------------------------------------------------- fraud review


class TransactionNotReviewableError(ConflictError):
    code = "transaction_not_reviewable"
    default_message = "Only a FLAGGED transaction awaiting review can be approved or rejected."


class TransactionAlreadyReviewedError(ConflictError):
    code = "transaction_already_reviewed"
    default_message = "The transaction was already reviewed with the opposite decision."


class SettlementBlockedError(ConflictError):
    code = "settlement_blocked"
    default_message = (
        "The transfer cannot be settled because an account is not active; "
        "it stays FLAGGED with its funds held. It can still be rejected."
    )


class FourEyesViolationError(PermissionDeniedError):
    code = "four_eyes_violation"
    default_message = "A transaction cannot be reviewed by the user who initiated it."


class FraudAlertNotFoundError(NotFoundError):
    code = "fraud_alert_not_found"
    default_message = "Fraud alert not found."


# ---------------------------------------------------------------- idempotency


class IdempotencyKeyInUseError(ConflictError):
    code = "idempotency_key_in_use"
    default_message = "A request with this Idempotency-Key is still being processed."

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds


class IdempotencyKeyReusedError(BusinessRuleViolationError):
    code = "idempotency_key_reused"
    default_message = "This Idempotency-Key was already used with a different request payload."


class DuplicateIdempotencyKeyError(ConflictError):
    """Raised by the repository when the DB unique constraint fires (handled internally)."""

    code = "duplicate_idempotency_key"
    default_message = "A transaction with this Idempotency-Key already exists."


# ---------------------------------------------------------------- pagination


class InvalidCursorError(BusinessRuleViolationError):
    code = "invalid_cursor"
    default_message = "The pagination cursor is invalid."
