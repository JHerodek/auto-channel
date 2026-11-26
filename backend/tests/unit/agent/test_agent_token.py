from autochannel.agent.auth import TOKEN_PREFIX, hash_token, new_agent_token


def test_token_is_shown_with_matching_hash_and_prefix() -> None:
    token, digest = new_agent_token()
    assert token.startswith(TOKEN_PREFIX)
    assert digest == hash_token(token)
    assert token != digest


def test_tokens_are_unique() -> None:
    assert new_agent_token()[0] != new_agent_token()[0]
