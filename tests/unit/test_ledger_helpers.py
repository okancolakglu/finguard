from decimal import Decimal

import pytest

from app.core.exceptions import CurrencyMismatchError
from app.models.account import Account
from app.models.enums import LedgerDirection
from app.services.ledger import ensure_same_currency, signed_amount


def test_credit_increases_and_debit_decreases_balance() -> None:
    amount = Decimal("12.3400")

    assert signed_amount(LedgerDirection.CREDIT, amount) == amount
    assert signed_amount(LedgerDirection.DEBIT, amount) == -amount


def test_a_balanced_pair_nets_to_zero() -> None:
    amount = Decimal("99.9999")

    net = signed_amount(LedgerDirection.DEBIT, amount) + signed_amount(
        LedgerDirection.CREDIT, amount
    )

    assert net == 0


def test_same_currency_passes() -> None:
    ensure_same_currency("TRY", Account(currency="TRY"), Account(currency="TRY"))


def test_currency_mismatch_is_rejected() -> None:
    with pytest.raises(CurrencyMismatchError):
        ensure_same_currency("TRY", Account(currency="TRY"), Account(currency="EUR"))
