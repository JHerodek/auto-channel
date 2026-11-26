"""F5-T17: o redirect e o `state` do OAuth usam a porta em que o servidor escuta de fato."""

from pathlib import Path

import pytest

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.db.engine import create_engine
from tests.conftest import migrated_db_url


@pytest.mark.parametrize("port", [8000, 51234])
def test_oauth_state_follows_effective_port(tmp_path: Path, port: int) -> None:
    app = create_app(
        build_security_settings(port),
        engine=create_engine(migrated_db_url(tmp_path)),
        run_worker=False,
    )
    assert app.state.oauth_port == port
    assert app.state.oauth_base_url == f"http://127.0.0.1:{port}"
