from autochannel.audit.service import redact


def test_redact_masks_sensitive_keys_in_depth() -> None:
    value = {"label": "x", "secret": "abc", "nested": {"api_key": "k"}}

    assert redact(value) == {"label": "x", "secret": "***", "nested": {"api_key": "***"}}


def test_redact_walks_lists_and_keeps_plain_values() -> None:
    value = [{"password_hint": "h", "name": "n"}, 3, None]

    assert redact(value) == [{"password_hint": "***", "name": "n"}, 3, None]


def test_redact_keeps_non_secret_keys_that_only_look_similar() -> None:
    value = {"max_tokens": 1000, "tokens_in": 5, "keyboard": "x", "monkey": "y"}

    assert redact(value) == value


def test_redact_covers_more_sensitive_names_and_camel_case() -> None:
    value = {
        "private_key": "a",
        "Authorization": "b",
        "cookie": "c",
        "apiKey": "d",
        "access_token": "e",
        "client-secret": "f",
        "credential": "g",
        "passwd": "h",
    }

    assert set(redact(value).values()) == {"***"}
