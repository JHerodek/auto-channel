"""Cota mensal de GB-s do Lambda (F6-T03b, passo 2). Funções puras, sem I/O."""

# TODO(F6-T03b): calibrar a estimativa de segundos com medições reais (regra empírica da ficha).
FPS_BASIS: float = 30.0
SECONDS_PER_FRAME_FACTOR: float = 4.0


def estimate_gb_s(memory_mb: int, est_seconds: float) -> float:
    """GB-s de uma invocação: memória em GB vezes segundos. 3072 MB x 60 s = 180.0 GB-s."""
    return memory_mb / 1024 * est_seconds


def estimate_seconds(frame_count: int) -> float:
    """Regra empírica da ficha: `frame_count / 30 x 4` segundos de execução."""
    return frame_count / FPS_BASIS * SECONDS_PER_FRAME_FACTOR


def lambda_allowed(spent_gb_s: float, estimate: float, cap: float) -> bool:
    return spent_gb_s + estimate <= cap
