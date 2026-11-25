"""`repr()` de objetos com segredo nunca contém o segredo (F5-T21 passo 3)."""

from datetime import UTC, datetime

from autochannel.publishers.facebook.auth import PageToken
from autochannel.publishers.instagram.auth import AppCredentials, LongToken
from autochannel.publishers.tiktok.auth import ClientCredentials
from autochannel.publishers.tiktok.auth import TokenSet as TikTokTokenSet
from autochannel.publishers.youtube.auth import TokenSet as YouTubeTokenSet

SECRET = "s3cr3t-valor-de-teste"  # noqa: S105


def _assert_hidden(obj: object) -> None:
    assert SECRET not in repr(obj)
    assert SECRET not in str(obj)


def test_youtube_token_set_hides_tokens() -> None:
    _assert_hidden(YouTubeTokenSet(access_token=SECRET, refresh_token=SECRET, scope="x"))


def test_tiktok_token_set_hides_tokens() -> None:
    _assert_hidden(
        TikTokTokenSet(
            access_token=SECRET,
            refresh_token=SECRET,
            open_id="o",
            expires_in=1,
            refresh_expires_in=1,
            scope="x",
        )
    )


def test_tiktok_client_credentials_hide_secret() -> None:
    _assert_hidden(ClientCredentials(client_key="k", client_secret=SECRET))


def test_meta_app_credentials_hide_secret() -> None:
    _assert_hidden(AppCredentials(app_id="1", app_secret=SECRET))


def test_meta_long_token_hides_token() -> None:
    _assert_hidden(LongToken(access_token=SECRET, expires_at=datetime.now(UTC)))


def test_facebook_page_token_hides_token() -> None:
    _assert_hidden(PageToken(page_id="1", name="Pagina", access_token=SECRET))
