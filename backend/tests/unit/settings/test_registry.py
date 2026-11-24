from autochannel.settings.registry import REGISTRY, Scope


def test_video_gen_accepts_only_global_and_project() -> None:
    assert REGISTRY["video_gen"].scopes == {Scope.GLOBAL, Scope.PROJECT}


def test_render_accepts_only_global() -> None:
    assert REGISTRY["render"].scopes == {Scope.GLOBAL}


def test_ai_accepts_all_scopes() -> None:
    assert REGISTRY["ai"].scopes == {Scope.GLOBAL, Scope.PROJECT, Scope.PRODUCTION}


def test_all_namespaces_are_registered() -> None:
    assert set(REGISTRY) == {
        "ai",
        "voice",
        "video",
        "video_gen",
        "render",
        "storage",
        "schedule",
        "audio",
        "strategy",
    }
