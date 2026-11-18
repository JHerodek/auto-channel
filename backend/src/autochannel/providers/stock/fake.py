"""`FakeStockProvider`: candidatos sintéticos e clipes gerados pelo FFmpeg. Nada de rede.

A consulta `"sem resultado"` não devolve candidatos (para testar a falha de uma cena).
"""

from dataclasses import dataclass
from pathlib import Path

from autochannel.providers.stock.port import StockCandidate
from autochannel.render.ffmpeg.run import run_checked

FAKE_CLIP_SECONDS = 4.0
NO_RESULT_QUERY = "sem resultado"


@dataclass
class FakeStockProvider:
    name: str = "fake"

    async def search(
        self,
        query: str,
        *,
        min_width: int,
        orientation: str,
        per_page: int = 10,
    ) -> list[StockCandidate]:
        if query.strip().lower() == NO_RESULT_QUERY:
            return []
        slug = "".join(ch for ch in query.lower() if ch.isalnum())[:24] or "vazio"
        return [
            StockCandidate(
                external_id=f"fake-{slug}-{index}",
                preview_url="",
                download_url=f"fake://{slug}/{index}",
                width=1280,
                height=720,
                duration_s=FAKE_CLIP_SECONDS,
                author="Autor fictício",
                page_url="https://example.invalid/fake",
                license="Fake License",
                attribution_required=False,
            )
            for index in range(3)
        ]

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        await run_checked(
            [
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"testsrc2=size=1280x720:rate=30:duration={FAKE_CLIP_SECONDS}",
                "-pix_fmt",
                "yuv420p",
                # O id entra nos metadados: cada clipe fake tem bytes próprios. Sem isso, o dedupe
                # por SHA-256 reaproveitaria o mesmo arquivo para clipes "diferentes".
                "-metadata",
                f"comment={candidate.external_id}",
                "-y",
                str(dest),
            ],
            timeout_s=120,
        )
        return dest
