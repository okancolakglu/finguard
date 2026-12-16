"""Domain exception hierarchy.

Services raise these; they carry a stable machine-readable ``code`` but no HTTP
knowledge. The API layer (``app.api.errors``) maps each category to a status code.
Concrete errors subclass a category, e.g. ``InsufficientFundsError(BusinessRuleViolationError)``.
"""

from typing import ClassVar


class DomainError(Exception):
    code: ClassVar[str] = "domain_error"
    default_message: ClassVar[str] = "The request could not be processed."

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


# ---------------------------------------------------------------- pagination


class InvalidCursorError(BusinessRuleViolationError):
    code = "invalid_cursor"
    default_message = "The pagination cursor is invalid."
