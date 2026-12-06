"""Project / track / cue API against the real database: contract, revisions, ownership."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.db.conftest import auth

P = "/api/v1/projects"


def cue(i: int, **kw: object) -> dict:
    return {"id": f"c{i}", "start": i * 2.0, "end": i * 2.0 + 1.5, "kind": "dialogue", "text": f"대사 {i}", **kw}


@pytest.fixture
def owner(make_user) -> dict:  # noqa: ANN001
    uid, email = make_user("A")
    return auth(uid, email)


@pytest.fixture
def other(make_user) -> dict:  # noqa: ANN001
    uid, email = make_user("B")
    return auth(uid, email)


def create(api: TestClient, headers: dict, **body: object) -> dict:
    res = api.post(P, headers=headers, json={"title": "프로젝트", **body})
    assert res.status_code in (200, 201), res.text
    return res.json()


def test_create_with_client_id_and_cues_roundtrip(api: TestClient, owner: dict) -> None:
    pid = str(uuid.uuid4())
    cues = [
        cue(0, speaker="화자 1", text="안녕하세요."),
        {"id": "fx", "start": 3.25, "end": 4.0, "kind": "effect", "text": "문 닫히는 소리"},
        {"id": "mu", "start": 0.5, "end": 9.999, "kind": "music", "text": "긴장감 있는 음악"},
    ]
    res = api.post(
        P,
        headers=owner,
        json={"id": pid, "title": " 내 영상 ", "media": {"kind": "local", "name": "a.mp4", "size": 10}, "cues": cues},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["id"] == pid
    assert body["title"] == "내 영상"
    assert body["revision"] == 1
    assert body["media"] == {"kind": "local", "name": "a.mp4", "size": 10}
    track = body["primary_track"]
    assert track["is_primary"] and track["revision"] == 1 and track["label"] == "한국어"
    got = {c["id"]: c for c in track["cues"]}
    assert got["c0"] == {
        "id": "c0",
        "start": 0.0,
        "end": 1.5,
        "kind": "dialogue",
        "speaker": "화자 1",
        "text": "안녕하세요.",
    }
    assert got["fx"]["start"] == 3.25 and got["fx"]["speaker"] is None
    assert got["mu"]["end"] == 9.999  # millisecond precision survives the ms round-trip
    assert [c["id"] for c in track["cues"]] == ["c0", "mu", "fx"]  # sorted by start


def test_create_is_idempotent_for_same_id(api: TestClient, owner: dict) -> None:
    pid = str(uuid.uuid4())
    first = api.post(P, headers=owner, json={"id": pid, "title": "A", "cues": [cue(1)]})
    again = api.post(P, headers=owner, json={"id": pid, "title": "바뀐 제목", "cues": []})
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["title"] == "A" and again.json()["cue_count"] == 1
    assert api.get(P, headers=owner).json()["total"] == 1


def test_someone_elses_id_cannot_be_reused(api: TestClient, owner: dict, other: dict) -> None:
    pid = str(uuid.uuid4())
    create(api, owner, id=pid)
    res = api.post(P, headers=other, json={"id": pid, "title": "가로채기"})
    assert res.status_code == 409
    assert api.get(f"{P}/{pid}", headers=owner).json()["title"] == "프로젝트"


def test_local_migration_is_not_duplicated(api: TestClient, owner: dict) -> None:
    create(api, owner, local_id="local-abc")
    res = api.post(P, headers=owner, json={"title": "다시", "local_id": "local-abc"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "already_migrated"


@pytest.mark.parametrize(
    "bad",
    [
        {"cues": [cue(1, start=-1)]},
        {"cues": [cue(1, start=5, end=5)]},
        {"cues": [cue(1, start=5, end=5.0004)]},  # rounds to the same millisecond
        {"cues": [cue(1, kind="narration")]},
        {"cues": [cue(1, speaker="가" * 21)]},
        {"cues": [cue(1, text="a" * 2001)]},
        {"cues": [cue(1), cue(1)]},
        {"title": "   "},
        {"title": "가" * 61},
        {"media": {"kind": "youtube", "url": "x"}},
        {"language": "korean language"},
    ],
)
def test_create_validation(api: TestClient, owner: dict, bad: dict) -> None:
    res = api.post(P, headers=owner, json={"title": "t", **bad})
    assert res.status_code == 422, res.text
    assert res.json()["error"]["code"] == "validation_error"


def test_list_is_newest_first_with_counts(api: TestClient, owner: dict, engine: Engine) -> None:
    a = create(api, owner, title="오래됨")
    b = create(api, owner, title="최근", cues=[cue(1), cue(2)])
    with engine.begin() as c:
        c.execute(text("update public.projects set title = title where id = :id"), {"id": b["id"]})
    items = api.get(P, headers=owner).json()["items"]
    assert [i["id"] for i in items] == [b["id"], a["id"]]
    assert items[0]["cue_count"] == 2 and items[0]["primary_track_id"] == b["primary_track"]["id"]


def test_update_project_with_revision(api: TestClient, owner: dict) -> None:
    p = create(api, owner)
    ok = api.patch(
        f"{P}/{p['id']}", headers=owner, json={"base_revision": 1, "title": "새 제목", "media": {"kind": "none"}}
    )
    assert ok.status_code == 200 and ok.json()["revision"] == 2 and ok.json()["title"] == "새 제목"
    stale = api.patch(f"{P}/{p['id']}", headers=owner, json={"base_revision": 1, "title": "옛 탭"})
    assert stale.status_code == 409
    error = stale.json()["error"]
    assert error["code"] == "revision_conflict" and error["details"] == [{"current_revision": 2}]
    assert api.get(f"{P}/{p['id']}", headers=owner).json()["title"] == "새 제목"


def test_save_cues_replace_and_patch(api: TestClient, owner: dict) -> None:
    p = create(api, owner, cues=[cue(1), cue(2), cue(3)])
    tid = p["primary_track"]["id"]
    url = f"/api/v1/tracks/{tid}/cues"

    patched = api.put(url, headers=owner, json={"mode": "patch", "base_revision": 1,
                                                "upsert": [cue(2, text="고침"), cue(4)], "delete": ["c1"]})  # fmt: skip
    assert patched.status_code == 200, patched.text
    assert patched.json()["revision"] == 2 and patched.json()["cue_count"] == 3
    cues = api.get(url, headers=owner).json()
    assert [c["id"] for c in cues["cues"]] == ["c2", "c3", "c4"] and cues["cues"][0]["text"] == "고침"

    replaced = api.put(url, headers=owner, json={"mode": "replace", "base_revision": 2, "cues": [cue(9)]})
    assert replaced.json()["cue_count"] == 1 and replaced.json()["revision"] == 3
    assert [c["id"] for c in api.get(url, headers=owner).json()["cues"]] == ["c9"]


def test_stale_cue_save_changes_nothing(api: TestClient, owner: dict) -> None:
    p = create(api, owner, cues=[cue(1)])
    url = f"/api/v1/tracks/{p['primary_track']['id']}/cues"
    assert (
        api.put(url, headers=owner, json={"mode": "replace", "base_revision": 1, "cues": [cue(2)]}).status_code == 200
    )
    stale = api.put(url, headers=owner, json={"mode": "replace", "base_revision": 1, "cues": []})
    assert stale.status_code == 409
    assert stale.json()["error"]["details"] == [{"current_revision": 2}]
    assert [c["id"] for c in api.get(url, headers=owner).json()["cues"]] == ["c2"]


def test_patch_cannot_upsert_and_delete_same_cue(api: TestClient, owner: dict) -> None:
    p = create(api, owner)
    url = f"/api/v1/tracks/{p['primary_track']['id']}/cues"
    res = api.put(url, headers=owner, json={"mode": "patch", "base_revision": 1, "upsert": [cue(1)], "delete": ["c1"]})
    assert res.status_code == 422


def test_three_thousand_cues(api: TestClient, owner: dict) -> None:
    many = [cue(i) for i in range(3000)]
    p = create(api, owner, cues=many)
    assert p["cue_count"] == 3000
    url = f"/api/v1/tracks/{p['primary_track']['id']}/cues"
    edit = api.put(
        url, headers=owner, json={"mode": "patch", "base_revision": 1, "upsert": [cue(10, text="한 줄 수정")]}
    )
    assert edit.json()["cue_count"] == 3000
    assert api.get(url, headers=owner).json()["cues"][10]["text"] == "한 줄 수정"


def test_other_user_gets_404_everywhere(api: TestClient, owner: dict, other: dict) -> None:
    p = create(api, owner, cues=[cue(1)])
    pid, tid = p["id"], p["primary_track"]["id"]
    assert api.get(f"{P}/{pid}", headers=other).status_code == 404
    assert api.patch(f"{P}/{pid}", headers=other, json={"base_revision": 1, "title": "x"}).status_code == 404
    assert api.delete(f"{P}/{pid}", headers=other).status_code == 404
    assert api.get(f"{P}/{pid}/tracks", headers=other).status_code == 404
    assert api.post(f"{P}/{pid}/tracks", headers=other, json={"language": "en", "label": "x"}).status_code == 404
    assert api.get(f"/api/v1/tracks/{tid}/cues", headers=other).status_code == 404
    put = api.put(f"/api/v1/tracks/{tid}/cues", headers=other, json={"mode": "replace", "base_revision": 1, "cues": []})
    assert put.status_code == 404
    assert api.get(P, headers=other).json() == {"items": [], "total": 0}
    assert api.get(f"{P}/{pid}", headers=owner).json()["cue_count"] == 1


def test_tracks_first_is_primary_and_more_can_be_added(api: TestClient, owner: dict) -> None:
    p = create(api, owner)
    added = api.post(
        f"{P}/{p['id']}/tracks",
        headers=owner,
        json={"language": "en", "label": "English", "source": "translation", "cues": [cue(1)]},
    )
    assert added.status_code == 201 and added.json()["is_primary"] is False
    tracks = api.get(f"{P}/{p['id']}/tracks", headers=owner).json()
    assert [(t["language"], t["is_primary"], t["cue_count"]) for t in tracks] == [("ko", True, 0), ("en", False, 1)]


def test_delete_project_removes_tracks_and_cues(api: TestClient, owner: dict, engine: Engine) -> None:
    p = create(api, owner, cues=[cue(1)])
    assert api.delete(f"{P}/{p['id']}", headers=owner).status_code == 204
    assert api.get(f"{P}/{p['id']}", headers=owner).status_code == 404
    with engine.connect() as c:
        left = c.execute(
            text("select count(*) from public.caption_cues where track_id = :t"), {"t": p["primary_track"]["id"]}
        )
        assert left.scalar() == 0


def test_requires_auth(api: TestClient) -> None:
    assert api.get(P).status_code == 401
