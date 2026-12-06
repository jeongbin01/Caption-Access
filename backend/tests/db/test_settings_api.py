"""Settings API against the real database."""

import pytest
from fastapi.testclient import TestClient

from tests.db.conftest import auth

S = "/api/v1/settings"


@pytest.fixture
def user(make_user) -> dict:  # noqa: ANN001
    return auth(*make_user())


def test_defaults_before_anything_is_saved(api: TestClient, user: dict) -> None:
    body = api.get(S, headers=user).json()
    assert body == {
        "ui_settings": {},
        "caption_style": None,
        "active_theme_ref": None,
        "revision": 0,
        "caption_styles": [],
        "themes": [],
    }


def test_first_save_then_revisioned_updates(api: TestClient, user: dict) -> None:
    first = api.patch(
        S, headers=user, json={"base_revision": 0, "ui_settings": {"mode": "dark"}, "caption_style": {"fontScale": 1.2}}
    )
    assert first.status_code == 200 and first.json()["revision"] == 1
    again_first = api.patch(S, headers=user, json={"base_revision": 0, "ui_settings": {"mode": "light"}})
    assert again_first.status_code == 409
    second = api.patch(
        S, headers=user, json={"base_revision": 1, "active_theme_ref": "builtin-default", "ui_settings": None}
    )
    body = second.json()
    assert (
        body["revision"] == 2
        and body["ui_settings"] == {"mode": "dark"}
        and body["active_theme_ref"] == "builtin-default"
    )
    assert api.patch(S, headers=user, json={"base_revision": 1, "caption_style": {}}).status_code == 409


def test_saved_styles_and_themes_upsert_by_local_id(api: TestClient, user: dict) -> None:
    for name in ("고대비", "고대비 v2"):
        res = api.put(f"{S}/caption-styles/style-1", headers=user, json={"name": name, "style": {"fontScale": 1.5}})
        assert res.status_code == 200
    for i in range(30):  # unlimited themes
        assert (
            api.put(
                f"{S}/themes/theme-{i}", headers=user, json={"name": f"테마 {i}", "theme": {"seed": "#6d4fe0"}}
            ).status_code
            == 200
        )
    body = api.get(S, headers=user).json()
    assert [(s["local_id"], s["name"]) for s in body["caption_styles"]] == [("style-1", "고대비 v2")]
    assert len(body["themes"]) == 30
    assert api.delete(f"{S}/themes/theme-0", headers=user).status_code == 204
    assert api.delete(f"{S}/themes/theme-0", headers=user).status_code == 404
    assert len(api.get(S, headers=user).json()["themes"]) == 29


def test_settings_are_private(api: TestClient, make_user) -> None:  # noqa: ANN001
    a, b = auth(*make_user()), auth(*make_user())
    api.put(f"{S}/themes/mine", headers=a, json={"name": "A 테마", "theme": {}})
    assert api.get(S, headers=b).json()["themes"] == []
    assert api.delete(f"{S}/themes/mine", headers=b).status_code == 404


@pytest.mark.parametrize(
    ("path", "body"),
    [
        (f"{S}/themes/x", {"name": "", "theme": {}}),
        (f"{S}/themes/x", {"name": "t", "theme": {"big": "a" * 40000}}),
        (f"{S}/themes/has space", {"name": "t", "theme": {}}),
        (f"{S}/caption-styles/x", {"name": "t", "style": []}),
    ],
)
def test_validation(api: TestClient, user: dict, path: str, body: dict) -> None:
    assert api.put(path, headers=user, json=body).status_code == 422
