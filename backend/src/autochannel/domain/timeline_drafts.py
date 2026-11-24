"""Versões por autosave do rascunho da timeline (F3-T11b, passo 3).

Não há timer no servidor: a checagem acontece na operação seguinte. Uma versão nova é aberta
quando passam `OPS_PER_VERSION` operações desde a última versão, ou `SECONDS_PER_VERSION` s
desde a última versão com pelo menos uma operação pendente (o que vier primeiro). Recebe `now`
por parâmetro, para o teste fixar a data.
"""

from datetime import UTC, datetime, timedelta

OPS_PER_VERSION = 10
SECONDS_PER_VERSION = 30


def _aware(moment: datetime) -> datetime:
    # SQLite devolve datas sem fuso; o projeto grava sempre em UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def should_freeze(ops_since_version: int, version_created_at: datetime, now: datetime) -> bool:
    """Diz se a versão atual deve ser congelada e uma nova aberta."""
    if ops_since_version <= 0:
        return False
    if ops_since_version >= OPS_PER_VERSION:
        return True
    return _aware(now) - _aware(version_created_at) >= timedelta(seconds=SECONDS_PER_VERSION)
