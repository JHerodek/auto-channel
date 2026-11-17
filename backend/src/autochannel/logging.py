"""Logging estruturado (structlog): JSON no desktop e console no perfil dev."""

import logging

import structlog


def configure_logging(profile: str, level: int = logging.INFO) -> None:
    """Configura o structlog conforme o perfil de implantação (ARQUITETURA §2)."""
    renderer: structlog.types.Processor
    if profile == "dev":
        renderer = structlog.dev.ConsoleRenderer()
    else:
        renderer = structlog.processors.JSONRenderer()

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
