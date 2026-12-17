"""The rule set, built from settings. Adding a rule = one module + one line here."""

from datetime import timedelta

from app.core.config import Settings
from app.services.fraud.base import FraudRule
from app.services.fraud.engine import FraudEngine
from app.services.fraud.rules.amount_anomaly import AmountAnomalyRule
from app.services.fraud.rules.multi_location import MultiLocationRule
from app.services.fraud.rules.new_recipient import NewRecipientLargeAmountRule
from app.services.fraud.rules.velocity import VelocityRule


def build_rules(settings: Settings) -> list[FraudRule]:
    s = settings
    candidates: list[tuple[bool, FraudRule]] = [
        (
            s.fraud_velocity_enabled,
            VelocityRule(
                max_transfers=s.fraud_velocity_max_transfers,
                window=timedelta(seconds=s.fraud_velocity_window_seconds),
                weight=s.fraud_velocity_weight,
            ),
        ),
        (
            s.fraud_location_enabled,
            MultiLocationRule(
                max_distinct=s.fraud_location_max_distinct, weight=s.fraud_location_weight
            ),
        ),
        (
            s.fraud_amount_enabled,
            AmountAnomalyRule(
                multiplier=s.fraud_amount_multiplier,
                min_history=s.fraud_amount_min_history,
                zscore_min_history=s.fraud_amount_zscore_min_history,
                zscore_threshold=s.fraud_amount_zscore_threshold,
                weight=s.fraud_amount_weight,
            ),
        ),
        (
            s.fraud_new_recipient_enabled,
            NewRecipientLargeAmountRule(
                threshold=s.fraud_new_recipient_threshold, weight=s.fraud_new_recipient_weight
            ),
        ),
    ]
    return [rule for enabled, rule in candidates if enabled]


def build_fraud_engine(settings: Settings) -> FraudEngine:
    return FraudEngine(build_rules(settings), settings)
