"""`FakePublisher`: publicador de teste. Não fala com rede; registra as chamadas."""

from autochannel.publishers.base import PublicationInput, UploadContext, UploadResult


class FakePublisher:
    platform = "youtube"

    def __init__(self) -> None:
        self.calls: list[PublicationInput] = []

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        self.calls.append(pub)
        video_id = f"fake-{len(self.calls):04d}"
        return UploadResult(
            external_id=video_id,
            url=f"https://youtu.be/{video_id}",
            quota_units_used=1600,
        )
