"""Política de retry por tipo de job. Tipos sem entrada usam a política padrão."""

from autochannel.jobs.retry import RetryPolicy

DEFAULT_POLICY = RetryPolicy()

POLICIES: dict[str, RetryPolicy] = {}


def get_policy(job_type: str) -> RetryPolicy:
    return POLICIES.get(job_type, DEFAULT_POLICY)
