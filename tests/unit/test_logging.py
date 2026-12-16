from app.core.logging import REDACTED, redact_sensitive


def test_redacts_sensitive_top_level_keys_case_insensitively() -> None:
    event = {"event": "login", "Password": "hunter2", "refresh_token": "abc", "user_id": "u1"}

    result = redact_sensitive(None, "info", event)

    assert result == {
        "event": "login",
        "Password": REDACTED,
        "refresh_token": REDACTED,
        "user_id": "u1",
    }


def test_redacts_nested_mappings_and_sequences() -> None:
    event = {
        "event": "outbound_call",
        "headers": {"Authorization": "Bearer x", "Accept": "json"},
        "attempts": [{"api_key": "k", "n": 1}],
    }

    result = redact_sensitive(None, "info", event)

    assert result["headers"] == {"Authorization": REDACTED, "Accept": "json"}
    assert result["attempts"] == [{"api_key": REDACTED, "n": 1}]
