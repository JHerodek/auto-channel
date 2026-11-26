from autochannel.config import Settings, effective_render_backends


def test_hybrid_defaults_to_agent_lambda_inline() -> None:
    settings = Settings(_env_file=None, deploy_profile="hybrid")
    assert effective_render_backends(settings) == ["agent", "lambda", "inline"]


def test_desktop_defaults_to_inline() -> None:
    settings = Settings(_env_file=None, deploy_profile="desktop")
    assert effective_render_backends(settings) == ["inline"]


def test_explicit_render_backends_wins() -> None:
    settings = Settings(_env_file=None, deploy_profile="hybrid", render_backends="inline")
    assert effective_render_backends(settings) == ["inline"]
