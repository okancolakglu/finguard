# 0015. Fraud scoring as a rule engine with a model-ready contract

- Status: Accepted
- Date: 2026-12-17

## Context
Every transfer must be scored in real time, inside the request, and the result must be
explainable to an analyst. The rules will change often: thresholds get tuned, rules get
added or retired, and a machine-learning model may join them later. Hard-coding checks
in `TransferService` would mix fraud policy with money movement and make every change
a change to the payment path.

## Decision
- A small contract in `app/services/fraud/base.py`:
  - `FraudContext`: the draft transfer, the caller, pre-collected signals, account
    statistics, the clock reading and a read-only data port.
  - `FraudRule.evaluate(ctx) -> RuleResult(code, triggered, score, details)`.
  - `FraudEngine` runs the rules, adds up the triggered weights, caps the total at 100
    and maps it to APPROVED / FLAGGED / REJECTED with the configured thresholds.
- One rule per file, built by `registry.build_rules(settings)`. Thresholds, windows,
  weights and on/off switches are settings, so tuning is a configuration change.
- `TransferService` depends on the `FraudEvaluator` protocol only. The engine is wired
  through dependency injection, and tests swap in a scripted evaluator.
- Weights 45/50/45/40 with thresholds 40/80: any single rule flags, any two reject.
  A unit test checks all 16 subsets.
- Every rule result is stored on the transaction (`fraud_evaluation`, JSONB). Each
  triggered rule of a FLAGGED or REJECTED transfer becomes a `fraud_alerts` row with
  its own review lifecycle.

## Consequences
- An ML model is "just another rule": it scores the context and returns its weight and
  feature attributions as `details`. Its rollout can start in shadow mode (weight 0,
  results logged) before it gets a real weight.
- Additive weights are easy to explain and tune, but they can't express interactions
  ("A only matters with B") except through a dedicated rule.
- Rules are evaluated sequentially. That is fine for a handful of cheap rules; a large
  rule set would need a latency budget per rule.
