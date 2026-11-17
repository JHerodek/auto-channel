"""Política de retry com backoff exponencial e jitter ("equal jitter"). Função pura."""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    base_seconds: float = 30
    factor: float = 2
    max_seconds: float = 3600


def compute_delay(attempt: int, policy: RetryPolicy, rng: random.Random) -> float:
    """Atraso após a tentativa `attempt` (1-based): fica entre a metade do teto e o teto."""
    ceiling = min(policy.max_seconds, policy.base_seconds * policy.factor ** (attempt - 1))
    return ceiling / 2 + rng.uniform(0, ceiling / 2)
