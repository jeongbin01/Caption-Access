"""Projects, caption tracks and cues. All times are seconds."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Query, Response, status

from app.api.deps import CurrentUser, UserDb
from app.core.errors import ErrorResponse
from app.schemas.project import (
    CuesSave,
    CuesSaveResult,
    ProjectCreate,
    ProjectDetail,
    ProjectList,
    ProjectOut,
    ProjectUpdate,
    TrackCreate,
    TrackCues,
    TrackOut,
)
from app.services import project as service

COMMON = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}}
CONFLICT = {409: {"model": ErrorResponse, "description": "revision이 달라요 (details[0].current_revision)"}}

router = APIRouter(tags=["projects"], responses=COMMON)


@router.get("/projects", response_model=ProjectList, summary="내 프로젝트 목록")
def list_projects(
    user: CurrentUser,
    db: UserDb,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectList:
    return service.list_projects(db, user, limit, offset)


@router.post(
    "/projects",
    response_model=ProjectDetail,
    status_code=status.HTTP_201_CREATED,
    summary="프로젝트 생성 (기본 트랙 포함)",
    description="같은 `id`로 다시 보내면 새로 만들지 않고 기존 프로젝트를 200으로 돌려줍니다(재시도·이전 안전).",
    responses={200: {"model": ProjectDetail, "description": "이미 있는 프로젝트"}, **CONFLICT},
)
def create_project(body: ProjectCreate, user: CurrentUser, db: UserDb, response: Response) -> ProjectDetail:
    project, created = service.create_project(db, user, body)
    if not created:
        response.status_code = status.HTTP_200_OK
    return project


@router.get("/projects/{project_id}", response_model=ProjectDetail, summary="프로젝트 상세 (기본 트랙 자막 포함)")
def get_project(project_id: uuid.UUID, user: CurrentUser, db: UserDb) -> ProjectDetail:
    return service.get_project(db, user, project_id)


@router.patch("/projects/{project_id}", response_model=ProjectOut, summary="프로젝트 수정", responses=CONFLICT)
def update_project(project_id: uuid.UUID, body: ProjectUpdate, user: CurrentUser, db: UserDb) -> ProjectOut:
    return service.update_project(db, user, project_id, body)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT, summary="프로젝트 삭제")
def delete_project(project_id: uuid.UUID, user: CurrentUser, db: UserDb) -> Response:
    service.delete_project(db, user, project_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/projects/{project_id}/tracks", response_model=list[TrackOut], summary="자막 트랙 목록")
def list_tracks(project_id: uuid.UUID, user: CurrentUser, db: UserDb) -> list[TrackOut]:
    return service.list_tracks(db, user, project_id)


@router.post(
    "/projects/{project_id}/tracks",
    response_model=TrackOut,
    status_code=status.HTTP_201_CREATED,
    summary="자막 트랙 추가",
)
def create_track(project_id: uuid.UUID, body: TrackCreate, user: CurrentUser, db: UserDb) -> TrackOut:
    return service.create_track(db, user, project_id, body)


@router.get("/tracks/{track_id}/cues", response_model=TrackCues, summary="트랙의 자막 Cue")
def get_cues(track_id: uuid.UUID, user: CurrentUser, db: UserDb) -> TrackCues:
    return service.get_cues(db, user, track_id)


@router.put(
    "/tracks/{track_id}/cues",
    response_model=CuesSaveResult,
    summary="자막 Cue 일괄 저장",
    description=(
        "`mode: replace` — 트랙 전체를 이 목록으로 바꿉니다. "
        "`mode: patch` — 바뀐 Cue만 `upsert`, 지운 Cue는 `delete`(Cue id)로 보냅니다. "
        "`base_revision`이 현재 revision과 다르면 409를 돌려주고 아무것도 바꾸지 않습니다."
    ),
    responses=CONFLICT,
)
def save_cues(track_id: uuid.UUID, body: Annotated[CuesSave, Body()], user: CurrentUser, db: UserDb) -> CuesSaveResult:
    return service.save_cues(db, user, track_id, body)
