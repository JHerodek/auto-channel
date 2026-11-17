from pathlib import Path

from autochannel.api.export_openapi import export_openapi
from autochannel.api.main import create_app


def test_version_operation_id_is_stable() -> None:
    schema = create_app().openapi()

    operation = schema["paths"]["/api/v1/system/version"]["get"]

    assert operation["operationId"] == "system_get_version"


def test_export_writes_openapi_json(tmp_path: Path) -> None:
    target = tmp_path / "openapi.json"

    export_openapi(str(target))

    assert target.read_text(encoding="utf-8").startswith("{")
    assert "/api/v1/system/version" in target.read_text(encoding="utf-8")
