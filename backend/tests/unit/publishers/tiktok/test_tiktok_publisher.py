"""Publicador do TikTok (F5-T04) com o TikTok simulado por `httpx.MockTransport`. Sem rede real."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.tiktok.publisher import CHUNK_BYTES, TikTokPublisher

MB = 1024 * 1024
STUB_TOKEN = "test-token-0000"  # noqa: S105 (valor inventado)
SIZE = 3 * CHUNK_BYTES + 7  # três partes: duas de 10 MB e a última absorve o resto
API_HOST = "open.tiktokapis.com"
UPLOAD_HOST = "open-upload.tiktokapis.com"


class FakeTikTok:
    """Servidor simulado: init, PUT de partes e status. Registra o que recebeu."""

    def __init__(self) -> None:
        self.inits: list[dict[str, Any]] = []
        self.parts: list[tuple[int, int, int]] = []
        self.fail_parts_once: set[int] = set()  # início da parte que responde 503 uma vez
        self.range_fail_once: set[int] = set()  # início da parte que responde 416 uma vez
        self.expire_first_put = False  # responde 403 ao primeiro PUT (upload_url vencido)
        self.init_error: str | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {API_HOST, UPLOAD_HOST}, request.url
        if request.method == "POST" and request.url.path.endswith("/video/init/"):
            self.inits.append(json.loads(request.content))
            if self.init_error:
                return httpx.Response(200, json={"error": {"code": self.init_error}})
            n = len(self.inits)
            return httpx.Response(
                200,
                json={
                    "data": {
                        "publish_id": f"pub-{n}",
                        "upload_url": f"https://{UPLOAD_HOST}/video/?upload_id={n}",
                    },
                    "error": {"code": "ok", "message": "", "log_id": "t"},
                },
            )
        if request.method == "PUT":
            start, end, total = _content_range(request.headers["Content-Range"])
            assert int(request.headers["Content-Length"]) == len(request.content)
            assert len(request.content) == end - start + 1
            if self.expire_first_put:
                self.expire_first_put = False
                return httpx.Response(403)
            if start in self.fail_parts_once:
                self.fail_parts_once.discard(start)
                return httpx.Response(503)
            if start in self.range_fail_once:
                self.range_fail_once.discard(start)
                return httpx.Response(416)  # progresso diferente do informado
            self.parts.append((start, end, total))
            return httpx.Response(201 if end + 1 == total else 206)
        if request.method == "POST" and request.url.path.endswith("/status/fetch/"):
            return httpx.Response(200, json={"data": {"status": "PUBLISH_COMPLETE"}})
        raise AssertionError(f"chamada inesperada: {request.method} {request.url}")


def _content_range(header: str) -> tuple[int, int, int]:
    span, total = header.removeprefix("bytes ").split("/")
    start, end = span.split("-")
    return int(start), int(end), int(total)


def _video(tmp_path: Path, size: int = SIZE) -> Path:
    path = tmp_path / "short.mp4"
    path.write_bytes(bytes(i % 251 for i in range(size)) if size < 1000 else b"\x07" * size)
    return path


def _pub(
    path: Path, caption: str = "Dormir melhor", width: int = 1080, height: int = 1920
) -> PublicationInput:
    info = VideoInfo(size_bytes=SIZE, duration_s=40.0, width=width, height=height)
    return PublicationInput(
        video_path=path,
        title="Sono",
        description="",
        tags=[],
        caption=caption,
        video_info=info,
    )


def _ctx(
    fake: FakeTikTok, saved: list[dict[str, Any]], resume: dict[str, Any] | None = None
) -> UploadContext:
    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    return UploadContext(
        access_token=STUB_TOKEN,
        save_state=save,
        resume_state=resume,
        transport=httpx.MockTransport(fake.handle),
    )


async def test_three_parts_go_in_order_with_content_range_and_private_level(tmp_path: Path) -> None:
    fake = FakeTikTok()
    saved: list[dict[str, Any]] = []
    path = _video(tmp_path)

    result = await TikTokPublisher().upload(_pub(path), _ctx(fake, saved))

    assert result.external_id == "pub-1"
    assert result.privacy == "SELF_ONLY"
    assert fake.parts == [
        (0, CHUNK_BYTES - 1, SIZE),
        (CHUNK_BYTES, 2 * CHUNK_BYTES - 1, SIZE),
        (2 * CHUNK_BYTES, SIZE - 1, SIZE),
    ]
    init = fake.inits[0]
    assert init["post_info"] == {"title": "Dormir melhor", "privacy_level": "SELF_ONLY"}
    assert init["source_info"] == {
        "source": "FILE_UPLOAD",
        "video_size": SIZE,
        "chunk_size": CHUNK_BYTES,
        "total_chunk_count": 3,
    }
    assert saved[0]["publish_id"] == "pub-1"  # o estado vem antes do primeiro byte
    assert [state["bytes_sent"] for state in saved[1:]] == [CHUNK_BYTES, 2 * CHUNK_BYTES]


async def test_a_failed_part_resumes_from_the_saved_offset(tmp_path: Path) -> None:
    fake = FakeTikTok()
    fake.fail_parts_once = {CHUNK_BYTES}  # a parte 2 falha uma vez
    saved: list[dict[str, Any]] = []
    path = _video(tmp_path)

    with pytest.raises(RetryableError):
        await TikTokPublisher().upload(_pub(path), _ctx(fake, saved))
    last_saved = saved[-1]
    assert last_saved["bytes_sent"] == CHUNK_BYTES

    result = await TikTokPublisher().upload(_pub(path), _ctx(fake, [], resume=last_saved))

    assert result.external_id == "pub-1"
    assert len(fake.inits) == 1  # retomou: não refez o init
    assert fake.parts[-2:] == [
        (CHUNK_BYTES, 2 * CHUNK_BYTES - 1, SIZE),
        (2 * CHUNK_BYTES, SIZE - 1, SIZE),
    ]


async def test_an_expired_upload_url_restarts_with_one_new_init(tmp_path: Path) -> None:
    fake = FakeTikTok()
    fake.expire_first_put = True
    saved: list[dict[str, Any]] = []

    result = await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, saved))

    assert len(fake.inits) == 2
    assert result.external_id == "pub-2"


async def test_refused_init_is_permanent(tmp_path: Path) -> None:
    fake = FakeTikTok()
    fake.init_error = "unaudited_client_can_only_post_to_private_accounts"

    with pytest.raises(PermanentError) as info:
        await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, []))

    assert info.value.code == "tiktok.unaudited_client_can_only_post_to_private_accounts"


async def test_validate_flags_landscape_and_long_caption(tmp_path: Path) -> None:

    publisher = TikTokPublisher()
    path = _video(tmp_path)

    wide = await publisher.validate(_pub(path, width=1920, height=1080))
    long_caption = await publisher.validate(_pub(path, caption="a" * 2201))
    fine = await publisher.validate(_pub(path))

    assert wide == ["aspect_not_vertical"]
    assert long_caption == ["caption_too_long"]
    assert fine == []


async def test_status_reports_publish_complete(tmp_path: Path) -> None:
    fake = FakeTikTok()
    status = await TikTokPublisher().status("pub-1", _ctx(fake, []))

    assert status.state == "done"


def test_small_file_goes_in_one_part_as_its_own_chunk_size() -> None:
    from autochannel.publishers.tiktok.chunks import plan_chunks

    assert plan_chunks(1 * MB, 1 * MB) == [(0, MB - 1)]


async def test_resume_after_the_file_changed_starts_a_new_init(tmp_path: Path) -> None:
    # O `Content-Range` declarado no `init` precisa bater com as partes que serão enviadas.
    fake = FakeTikTok()
    fake.fail_parts_once = {CHUNK_BYTES}
    saved: list[dict[str, Any]] = []
    path = _video(tmp_path)
    with pytest.raises(RetryableError):
        await TikTokPublisher().upload(_pub(path), _ctx(fake, saved))
    last_saved = saved[-1]

    changed = _video(tmp_path, size=SIZE + 10)  # outro arquivo: outra partição
    new_size = PublicationInput(
        video_path=changed,
        title="Sono",
        description="",
        tags=[],
        caption="Dormir melhor",
        video_info=VideoInfo(size_bytes=SIZE + 10, duration_s=40.0, width=1080, height=1920),
    )
    result = await TikTokPublisher().upload(new_size, _ctx(fake, [], resume=last_saved))

    assert result.external_id == "pub-2"  # o envio novo tem outro publish_id
    assert len(fake.inits) == 2  # não reaproveitou o init antigo
    assert fake.inits[-1]["source_info"]["video_size"] == SIZE + 10


async def test_a_range_mismatch_restarts_the_upload_with_one_new_init(tmp_path: Path) -> None:
    fake = FakeTikTok()
    fake.range_fail_once = {CHUNK_BYTES}  # o TikTok diz que o progresso está diferente
    result = await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, []))

    assert result.external_id == "pub-2"  # um init novo, não uma retentativa com o mesmo
    assert len(fake.inits) == 2


async def test_a_200_or_206_on_the_last_part_counts_as_complete(tmp_path: Path) -> None:
    class LastPart200(FakeTikTok):
        def handle(self, request: httpx.Request) -> httpx.Response:
            response = super().handle(request)
            if request.method == "PUT" and response.status_code == 201:
                return httpx.Response(200)
            return response

    fake = LastPart200()
    result = await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, []))

    assert result.external_id == "pub-1"


@pytest.mark.parametrize("code", ["spam_risk_too_many_posts", "rate_limit_exceeded"])
async def test_posting_limits_are_retryable_with_a_portuguese_message(
    tmp_path: Path, code: str
) -> None:
    fake = FakeTikTok()
    fake.init_error = code

    with pytest.raises(RetryableError) as info:
        await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, []))

    assert info.value.code == f"tiktok.{code}"
    assert "tentada de novo" in str(info.value)
    assert code not in str(info.value)


async def test_the_raw_tiktok_message_never_reaches_the_user(tmp_path: Path) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"error": {"code": "invalid_param", "message": "Raw English text"}}
        )

    ctx = _ctx(FakeTikTok(), [])
    ctx.transport = httpx.MockTransport(handle)

    with pytest.raises(PermanentError) as info:
        await TikTokPublisher().upload(_pub(_video(tmp_path)), ctx)

    assert "Raw English text" not in str(info.value)
    assert "recusou" in str(info.value)


@pytest.mark.parametrize("data", [{}, {"publish_id": "p1"}, {"upload_url": "https://x"}, None])
async def test_init_without_the_fields_is_a_permanent_response_error(
    tmp_path: Path, data: dict[str, Any] | None
) -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": data, "error": {"code": "ok"}})

    ctx = _ctx(FakeTikTok(), [])
    ctx.transport = httpx.MockTransport(handle)

    with pytest.raises(PermanentError) as info:
        await TikTokPublisher().upload(_pub(_video(tmp_path)), ctx)

    assert info.value.code == "tiktok.response"


async def test_two_403_responses_fail_permanently_after_one_new_init(tmp_path: Path) -> None:
    class AlwaysExpired(FakeTikTok):
        def handle(self, request: httpx.Request) -> httpx.Response:
            if request.method == "PUT":
                return httpx.Response(403)
            return super().handle(request)

    fake = AlwaysExpired()
    with pytest.raises(PermanentError) as info:
        await TikTokPublisher().upload(_pub(_video(tmp_path)), _ctx(fake, []))

    assert info.value.code == "tiktok.upload_expired"
    assert len(fake.inits) == 2


async def test_a_file_that_needs_more_than_1000_parts_is_a_permanent_error(
    tmp_path: Path,
) -> None:
    huge = PublicationInput(
        video_path=_video(tmp_path),
        title="Sono",
        description="",
        tags=[],
        caption="x",
        video_info=VideoInfo(
            size_bytes=1001 * CHUNK_BYTES, duration_s=40.0, width=1080, height=1920
        ),
    )
    fake = FakeTikTok()

    with pytest.raises(PermanentError) as info:
        await TikTokPublisher().upload(huge, _ctx(fake, []))

    assert info.value.code == "tiktok.file_too_large"
    assert fake.inits == []
