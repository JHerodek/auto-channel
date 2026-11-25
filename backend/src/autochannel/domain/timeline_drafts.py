"""Versões por autosave do rascunho da timeline (F3-T11b, passo 3).

Não há timer no servidor: a checagem acontece na operação seguinte. Uma versão nova é aberta
quando passam `OPS_PER_VERSION` operações desde a última versão, ou quando a edição para por
`SECONDS_PER_VERSION` s (inatividade, medida desde a última operação) com pelo menos uma operação
pendente (o que vier primeiro). Em edição contínua, só o limite de operações congela. Recebe `now`
por parâmetro, para o teste fixar a data.
"""

from datetime import UTC, datetime, timedelta

OPS_PER_VERSION = 10
SECONDS_PER_VERSION = 30


def _aware(moment: datetime) -> datetime:
    # SQLite devolve datas sem fuso; o projeto grava sempre em UTC.
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def reached_op_limit(ops_since_version: int) -> bool:
    """Depois de gravar uma operação: a versão já tem operações demais e deve ser congelada."""
    return ops_since_version >= OPS_PER_VERSION


def paused_since_last_op(pending_ops: int, last_op_at: datetime, now: datetime) -> bool:
    """Antes de gravar uma operação: houve uma pausa de `SECONDS_PER_VERSION` s desde a última
    operação, e a versão atual (o trecho de edição antes da pausa) deve ser congelada."""
    if pending_ops <= 0:
        return False
    return _aware(now) - _aware(last_op_at) >= timedelta(seconds=SECONDS_PER_VERSION)
