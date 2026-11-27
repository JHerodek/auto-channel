"""Linha de comando: `autochannel serve` e `autochannel reset-login` (ADR-012)."""

import argparse
import asyncio
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel import __version__
from autochannel.agent.client import AgentClient
from autochannel.agent.config import AgentConfig, AgentConfigError, load_agent_config
from autochannel.agent.runner import AgentRunner
from autochannel.agent.service import AgentFatalError, run_loop
from autochannel.api.auth.service import reset_login, unlock_password_lock
from autochannel.audit.service import record
from autochannel.backup.create import create_backup_sync
from autochannel.backup.manifest import AssetRef, Scope
from autochannel.backup.restore import RestoreError, restore_backup
from autochannel.config import data_paths, ensure_dirs, get_settings, installation_paths
from autochannel.db.engine import create_engine
from autochannel.db.migrate import upgrade_to_head
from autochannel.db.models.asset import Asset
from autochannel.dev_seed import seed_dev
from autochannel.repair.database import checkpoint_wal
from autochannel.repair.report import Status
from autochannel.repair.run import run_repair
from autochannel.secrets.kek import _MissingKekProvider, kek_from_env
from autochannel.server import LOCAL_HOST, serve


async def _reset_login_async(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            await reset_login(session)
            await record(
                session,
                actor_type="system",
                actor_id="cli",
                project_id=None,
                action="auth.reset_login",
                entity="user",
                entity_id="local",
                now=datetime.now(UTC),
            )
            await session.commit()
    finally:
        await engine.dispose()


def reset_login_command(database_url: str) -> int:
    asyncio.run(_reset_login_async(database_url))
    print("Login desligado.")
    return 0


async def _unlock_login_async(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            await unlock_password_lock(session)
            await record(
                session,
                actor_type="system",
                actor_id="cli",
                project_id=None,
                action="auth.unlock_password",
                entity="user",
                entity_id="local",
                now=datetime.now(UTC),
            )
            await session.commit()
    finally:
        await engine.dispose()


def unlock_login_command(database_url: str) -> int:
    asyncio.run(_unlock_login_async(database_url))
    print("Bloqueio por tentativas removido. O login continua ligado.")
    return 0


async def _asset_refs_async(database_url: str) -> list[AssetRef]:
    """Mesma lista de `backup.create` (uma entrada por chave), lida pelo SQLAlchemy."""
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            rows = (
                await session.execute(
                    select(
                        Asset.storage_key,
                        Asset.kind,
                        Asset.retention,
                        Asset.sha256,
                        Asset.size_bytes,
                    )
                )
            ).all()
    finally:
        await engine.dispose()
    return list(
        {
            key: AssetRef(key, kind, retention, sha, size)
            for key, kind, retention, sha, size in rows
        }.values()
    )


def backup_command(data_dir: Path, out: Path, scope: Scope) -> int:
    """`backup` (F2-T13b): zip offline, sem subir o servidor. O destino vem da linha de comando."""
    paths = installation_paths(data_dir)
    if not paths.db.is_file():
        print("Sem banco nesta pasta; nada a copiar.")
        return 1
    refs = asyncio.run(_asset_refs_async(f"sqlite+aiosqlite:///{paths.db.as_posix()}"))
    target = create_backup_sync(
        db_path=paths.db,
        storage_root=paths.storage,
        backups_dir=out,
        assets=refs,
        scope=scope,
        now=datetime.now(UTC),
        prune=False,  # a pasta é do usuário: nunca apagar backups antigos daqui
    )
    print(target)
    return 0


def checkpoint_command(data_dir: Path | None) -> int:
    """`checkpoint` (F2-T13a): consolida o WAL antes de desinstalar. Sem banco, não faz nada."""
    target = data_dir or data_paths(get_settings()).db.parent
    db = installation_paths(target).db
    if not db.exists():
        print("Sem banco nesta pasta; nada a consolidar.")
        return 0
    result = checkpoint_wal(db)
    print(result.message)
    return 1 if result.status is Status.WARN else 0


def repair_command(data_dir: Path | None) -> int:
    """`--repair` (F2-T11): verifica e conserta sem tocar em dados do usuário."""
    target = data_dir or data_paths(get_settings()).db.parent
    return run_repair(target, datetime.now(UTC))


def restore_command(archive: Path, data_dir: Path | None) -> int:
    """Restaura um backup offline (F2-T08). O desktop para o backend antes de chamar isto."""
    target = data_dir or data_paths(get_settings()).db.parent
    try:
        kept = restore_backup(archive, target, current_version=__version__, now=datetime.now(UTC))
    except RestoreError as exc:
        print(f"Restauração recusada: {exc}. Os dados atuais não foram alterados.")
        return 1
    print("Backup restaurado.")
    if kept is not None:
        print(f"Dados anteriores guardados em: {kept}")
    return 0


async def _run_agent(config: AgentConfig, work_root: Path) -> None:
    """Laço do agente de render (F6-T05): pede trabalho até ser interrompido."""
    stop = asyncio.Event()
    timeout = httpx.Timeout(60.0, connect=10.0)  # o lease fica aberto até ~25 s no servidor
    async with httpx.AsyncClient(timeout=timeout) as http:
        client = AgentClient(config.base_url, config.token, config.signing_key, http)
        await run_loop(AgentRunner(client, work_root=work_root), stop=stop)


def agent_run_command(
    url: str, token_file: Path, signing_key_file: Path, work_dir: Path | None
) -> int:
    """`agent run`: segredos por arquivo. Código 2 = configuração, 3 = token recusado."""
    try:
        config = load_agent_config(url, token_file, signing_key_file)
    except AgentConfigError as error:
        print(f"Agente não iniciado: {error}", file=sys.stderr)
        return 2
    root = work_dir or Path(tempfile.gettempdir()) / "autochannel-agent"
    try:
        asyncio.run(_run_agent(config, root))
    except AgentFatalError as error:
        print(f"Agente parado: {error}. Gere um novo agente na tela Agentes.", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autochannel")
    parser.add_argument(
        "--repair", action="store_true", help="repara a instalação (igual a `repair`)"
    )
    parser.add_argument("--data-dir", type=Path, default=None, help="pasta de dados da instalação")
    subparsers = parser.add_subparsers(dest="command")
    serve_parser = subparsers.add_parser("serve", help="inicia a API local")
    serve_parser.add_argument("--host", default=LOCAL_HOST)
    serve_parser.add_argument("--port", type=int, default=8000)
    serve_parser.add_argument("--reload", action="store_true", help="recarrega ao salvar (dev)")
    serve_parser.add_argument(
        "--no-listen",
        action="store_true",
        help="só prepara pastas e banco e sai (testes)",
    )
    backup_parser = subparsers.add_parser(
        "backup", help="gera um zip de backup offline (usado pelo desinstalador)"
    )
    backup_parser.add_argument("--data-dir", type=Path, required=True)
    backup_parser.add_argument("--out", type=Path, required=True)
    backup_parser.add_argument("--scope", choices=["data", "full"], default="data")
    checkpoint_parser = subparsers.add_parser(
        "checkpoint", help="consolida o WAL do banco (usado pelo desinstalador)"
    )
    checkpoint_parser.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    repair_parser = subparsers.add_parser("repair", help="repara a instalação (nunca toca dados)")
    # SUPPRESS: sem --data-dir aqui, vale o valor do nível superior (ou o padrão).
    repair_parser.add_argument("--data-dir", type=Path, default=argparse.SUPPRESS)
    subparsers.add_parser("reset-login", help="desliga o login local (sem senha)")
    subparsers.add_parser(
        "unlock-login", help="remove o bloqueio por tentativas sem desligar o login"
    )
    agent_parser = subparsers.add_parser("agent", help="agente de render (F6-T05)")
    agent_commands = agent_parser.add_subparsers(dest="agent_command", required=True)
    agent_run = agent_commands.add_parser("run", help="roda o agente em laço (só saída HTTPS)")
    agent_run.add_argument("--url", required=True, help="URL do painel, ex.: https://painel.x.com")
    agent_run.add_argument("--token-file", type=Path, required=True)
    agent_run.add_argument("--signing-key-file", type=Path, required=True)
    agent_run.add_argument("--work-dir", type=Path, default=None)
    subparsers.add_parser("migrate", help="aplica as migrações do banco (alembic upgrade head)")
    subparsers.add_parser("seed-dev", help="cria dados FAKE de gasto (só perfil dev)")
    restore_parser = subparsers.add_parser("restore", help="restaura um backup .zip (offline)")
    restore_parser.add_argument("archive", type=Path)
    restore_parser.add_argument("--data-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.repair or args.command == "repair":
        return repair_command(getattr(args, "data_dir", None))
    if args.command is None:
        parser.print_help()
        return 2
    if args.command == "backup":
        return backup_command(args.data_dir, args.out, args.scope)
    if args.command == "checkpoint":
        return checkpoint_command(getattr(args, "data_dir", None))
    if args.command == "unlock-login":
        return unlock_login_command(get_settings().database_url)
    if args.command == "reset-login":
        settings = get_settings()
        if settings.deploy_profile == "hybrid":
            # Painel online (F6-T05): o login é obrigatório. Quem perdeu a senha usa o código.
            print(
                "No painel online o login é obrigatório; use o código de recuperação "
                "para trocar a senha.",
                file=sys.stderr,
            )
            raise SystemExit(2)
        return reset_login_command(settings.database_url)
    if args.command == "restore":
        return restore_command(args.archive, args.data_dir)
    if args.command == "agent":
        return agent_run_command(args.url, args.token_file, args.signing_key_file, args.work_dir)
    if args.command == "migrate":
        upgrade_to_head()
        print("Banco atualizado.")
        return 0
    if args.command == "seed-dev":
        settings = get_settings()
        kek = kek_from_env(settings.app_master_key.get_secret_value())
        project_id = asyncio.run(
            seed_dev(settings.database_url, settings.deploy_profile, datetime.now(UTC), kek)
        )
        print(f"Dados FAKE criados no projeto {project_id}.")
        if isinstance(kek, _MissingKekProvider):
            print("Aviso: APP_MASTER_KEY vazia; chaves FAKE não foram gravadas.")
        return 0
    # serve: cria as pastas da instalação e aplica as migrações antes de abrir a porta.
    ensure_dirs(data_paths(get_settings()))
    if args.no_listen:
        upgrade_to_head()
        return 0
    serve(host=args.host, port=args.port, reload=args.reload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
