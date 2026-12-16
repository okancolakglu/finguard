import pytest

from app.api.deps import require_roles
from app.core.exceptions import PermissionDeniedError
from app.models.enums import Role
from app.models.user import User


def _user(role: Role) -> User:
    return User(email="someone@finguard.io", password_hash="x", role=role)


@pytest.mark.parametrize("role", [Role.ANALYST, Role.ADMIN])
def test_allowed_roles_pass_through(role: Role) -> None:
    user = _user(role)

    assert require_roles(Role.ANALYST, Role.ADMIN)(user) is user


@pytest.mark.parametrize("role", [Role.USER, Role.ANALYST])
def test_other_roles_are_denied(role: Role) -> None:
    with pytest.raises(PermissionDeniedError):
        require_roles(Role.ADMIN)(_user(role))
