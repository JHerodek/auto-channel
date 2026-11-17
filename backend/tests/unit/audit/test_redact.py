from autochannel.audit.service import redact


def test_redact_masks_sensitive_keys_in_depth() -> None:
    value = {"label": "x", "secret": "abc", "nested": {"api_key": "k"}}

    assert redact(value) == {"label": "x", "secret": "***", "nested": {"api_key": "***"}}


def test_redact_walks_lists_and_keeps_plain_values() -> None:
    value = [{"password_hint": "h", "name": "n"}, 3, None]

    assert redact(value) == [{"password_hint": "***", "name": "n"}, 3, None]
