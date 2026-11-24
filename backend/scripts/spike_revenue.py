"""Spike de receita do YouTube (F4-T09): sondagem manual, fora da suíte de testes.

Uso (o usuário roda contra o canal dele no YPP):
    uv run python scripts/spike_revenue.py --account <id-da-conta-social>

Faz uma consulta por métrica isolada e uma com o grupo inteiro, em dois modos: canal
(`dimensions=day`) e por vídeo (`dimensions=video`). A saída traz só o status HTTP, o motivo
de erro e os nomes das colunas devolvidas. Valores financeiros nunca são impressos.
"""

import argparse
import asyncio
import sys
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx

from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.session import create_session_factory
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.secrets.kek import kek_from_env

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
METRICS = (
    "estimatedRevenue",
    "estimatedAdRevenue",
    "estimatedRedPartnerRevenue",
    "grossRevenue",
    "cpm",
    "playbackBasedCpm",
    "monetizedPlaybacks",
    "adImpressions",
)
MODES: dict[str, dict[str, str]] = {
    "canal": {"ids": "channel==MINE", "dimensions": "day"},
    "por_video": {"ids": "channel==MINE", "dimensions": "video"},
}
GROUP = "grupo"


def _window(today: date) -> tuple[str, str]:
    """Janela D-30 a D-3: a receita do YouTube é estimada e só fecha alguns dias depois."""
    return (today - timedelta(days=30)).isoformat(), (today - timedelta(days=3)).isoformat()


def _reason(response: httpx.Response) -> str:
    """Motivo curto do erro (ex.: `badRequest`). Nunca o corpo inteiro."""
    try:
        error: Any = response.json().get("error", {})
        errors = error.get("errors") or [{}]
        return str(errors[0].get("reason") or error.get("message", ""))[:60]
    except (ValueError, AttributeError, IndexError):
        return ""


def _probe(
    client: httpx.Client, token: str, metrics: str, mode: dict[str, str], window: tuple[str, str]
) -> str:
    params = {
        "startDate": window[0],
        "endDate": window[1],
        "metrics": metrics,
        **mode,
    }
    response = client.get(REPORTS_URL, params=params, headers={"Authorization": f"Bearer {token}"})
    if response.status_code != 200:
        return f"{response.status_code} ({_reason(response)})"
    names = [str(column.get("name", "?")) for column in response.json().get("columnHeaders", [])]
    return f"200 colunas: {','.join(names)}"


async def _access_token(account_id: uuid.UUID) -> str:
    settings = get_settings()
    engine = create_engine(settings.database_url)
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            account = await session.get(SocialAccount, account_id)
            if account is None:
                raise SystemExit("conta social não encontrada")
            kek = kek_from_env(settings.app_master_key.get_secret_value())
            token = await access_token_for(session, kek, account)
            await session.commit()
            return token
    finally:
        await engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sondagem das métricas de receita da YouTube Analytics API (spike F4-T09).",
    )
    parser.add_argument(
        "--account",
        required=True,
        type=uuid.UUID,
        help="id da conta social do YouTube (tabela social_accounts)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    token = asyncio.run(_access_token(args.account))
    window = _window(datetime.now(UTC).date())
    print("Métrica | canal (dia) | por vídeo")
    with httpx.Client(timeout=60.0) as client:
        for metric in METRICS:
            cells = [_probe(client, token, metric, mode, window) for mode in MODES.values()]
            print(f"{metric} | {cells[0]} | {cells[1]}")
        group_cells = [
            _probe(client, token, ",".join(METRICS), mode, window) for mode in MODES.values()
        ]
        print(f"{GROUP} | {group_cells[0]} | {group_cells[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
