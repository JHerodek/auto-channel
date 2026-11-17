import structlog

from autochannel.logging import configure_logging


def test_dev_profile_uses_console_renderer() -> None:
    configure_logging("dev")

    processors = structlog.get_config()["processors"]

    assert isinstance(processors[-1], structlog.dev.ConsoleRenderer)


def test_desktop_profile_uses_json_renderer() -> None:
    configure_logging("desktop")

    processors = structlog.get_config()["processors"]

    assert isinstance(processors[-1], structlog.processors.JSONRenderer)
