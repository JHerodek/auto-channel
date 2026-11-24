# Empacota o backend como processo único (modo onedir). Os caminhos são relativos a este arquivo.
# Esboço da ficha F2-T02: confirme as opções na documentação do PyInstaller se algo mudar.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821  (SPECPATH é injetado pelo PyInstaller)

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(ROOT / "migrations"), "migrations"),
        (str(ROOT / "alembic.ini"), "."),
        # Versão do FFmpeg fixada (entra no hash do render); lida por render/ffmpeg/binaries.py.
        (str(ROOT.parent / "ffmpeg.lock"), "."),
        (str(ROOT / "src" / "autochannel" / "render" / "fonts"), "autochannel/render/fonts"),
        (
            str(ROOT / "src" / "autochannel" / "providers" / "llm" / "prompts" / "seeds"),
            "autochannel/providers/llm/prompts/seeds",
        ),
    ],
    hiddenimports=[
        *collect_submodules("autochannel"),
        "aiosqlite",
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan.on",
    ],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="autochannel-server",
    console=True,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="autochannel-server",
)
