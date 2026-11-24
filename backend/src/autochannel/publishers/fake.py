"""`FakePublisher`: publicador de teste. Não fala com rede; registra as chamadas."""

from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)

DEFAULT_CAPABILITIES = Capabilities(
    native_schedule=True,
    max_video_bytes=10 * 1024 * 1024 * 1024,
    max_duration_s=3600,
    formats=frozenset({"long", "short", "reel", "post"}),
)


class FakePublisher:
    def __init__(
        self,
        platform: str = "youtube",
        capabilities: Capabilities | None = None,
        problems: list[str] | None = None,
    ) -> None:
        self.platform = platform
        self.capabilities = capabilities or DEFAULT_CAPABILITIES
        self.problems = list(problems or [])
        self.calls: list[PublicationInput] = []
        self.validated: list[PublicationInput] = []

    async def validate(self, pub: PublicationInput) -> list[str]:
        self.validated.append(pub)
        return list(self.problems)

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        self.calls.append(pub)
        video_id = f"fake-{len(self.calls):04d}"
        return UploadResult(
            external_id=video_id,
            url=f"https://example.invalid/{self.platform}/{video_id}",
            quota_units_used=1600 if self.platform == "youtube" else 0,
        )

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        return RemoteStatus(state="done")
