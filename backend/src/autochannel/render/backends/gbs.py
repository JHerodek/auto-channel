"""Teto mensal de GB-s do Lambda (F6-T03b). Funções puras.

Preço e cota: https://aws.amazon.com/lambda/pricing/ (verificado em 26/11/2026; o *always free*
é de 400.000 GB-s/mês). O teto padrão fica abaixo disso, com folga.
# TODO(F6-T03b): calibrar a estimativa de segundos com dados reais de render.
"""

SECONDS_PER_FRAME_DIVISOR = 30
SECONDS_PER_FRAME_FACTOR = 4


def estimate_gb_s(memory_mb: int, est_seconds: float) -> float:
    return memory_mb / 1024 * est_seconds


def estimate_seconds(frame_count: int) -> float:
    """Regra empírica: frame_count / 30 x 4 s de execução."""
    return frame_count / SECONDS_PER_FRAME_DIVISOR * SECONDS_PER_FRAME_FACTOR


def lambda_allowed(spent_gb_s: float, estimate: float, cap: float) -> bool:
    return spent_gb_s + estimate <= cap
