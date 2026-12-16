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
