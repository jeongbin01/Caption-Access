"""Finding which queued AI jobs still have a broker message (recover_stale resends only lost ones).

Messages are built the way Celery and kombu's Redis transport store them: protocol-2 task
headers from Celery itself, wrapped in kombu's envelope; taken-but-unacked messages sit in the
"unacked" hash as [message, exchange, routing_key].
"""

import base64
import json
import uuid

from app.workers import ai_tasks
from app.workers.celery_app import celery_app


def broker_message(task: str, job_id: str) -> bytes:
    task_id = str(uuid.uuid4())
    headers, properties, body, _ = celery_app.amqp.as_task_v2(task_id, task, args=[job_id])
    envelope = {
        "body": base64.b64encode(json.dumps(body).encode()).decode(),
        "content-encoding": "utf-8",
        "content-type": "application/json",
        "headers": headers,
        "properties": {**properties, "body_encoding": "base64", "delivery_tag": str(uuid.uuid4())},
    }
    return json.dumps(envelope).encode()


class FakeRedis:
    """The handful of Redis calls recover_stale makes (lock, queue snapshot)."""

    def __init__(self) -> None:
        self.lists: dict[str, list[bytes]] = {}
        self.hashes: dict[str, dict[str, bytes]] = {}
        self.strings: dict[str, str] = {}

    # single_run lock
    def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:  # noqa: ARG002
        if nx and key in self.strings:
            return False
        self.strings[key] = value
        return True

    def eval(self, _script: str, _n: int, key: str, token: str) -> int:
        if self.strings.get(key) == token:
            del self.strings[key]
            return 1
        return 0

    def pipeline(self, transaction: bool = True) -> "FakePipeline":  # noqa: ARG002
        return FakePipeline(self)


class FakePipeline:
    def __init__(self, r: FakeRedis) -> None:
        self.r = r
        self.calls: list = []

    def llen(self, key: str) -> None:
        self.calls.append(lambda: len(self.r.lists.get(key, [])))

    def hlen(self, key: str) -> None:
        self.calls.append(lambda: len(self.r.hashes.get(key, {})))

    def lrange(self, key: str, _start: int, _end: int) -> None:
        self.calls.append(lambda: list(self.r.lists.get(key, [])))

    def hvals(self, key: str) -> None:
        self.calls.append(lambda: list(self.r.hashes.get(key, {}).values()))

    def execute(self) -> list:
        out = [call() for call in self.calls]
        self.calls = []
        return out


def test_finds_jobs_waiting_in_the_queue_and_taken_by_a_worker() -> None:
    waiting, taken, other_task, lost = (str(uuid.uuid4()) for _ in range(4))
    r = FakeRedis()
    r.lists["celery"] = [broker_message("ai.process_job", waiting), broker_message("media.purge_expired", other_task)]
    r.lists["celery\x06\x163"] = []
    unacked = json.dumps([json.loads(broker_message("ai.process_job", taken)), "", "celery"]).encode()
    r.hashes["unacked"] = {"tag-1": unacked}

    found = ai_tasks.job_ids_in_broker(r, "celery")  # type: ignore[arg-type]

    assert found == {waiting, taken}
    assert lost not in found and other_task not in found


def test_priority_sub_queues_are_read() -> None:
    job = str(uuid.uuid4())
    r = FakeRedis()
    r.lists["celery\x06\x169"] = [broker_message("ai.process_job", job)]
    assert ai_tasks.job_ids_in_broker(r, "celery") == {job}  # type: ignore[arg-type]


def test_a_queue_too_long_to_scan_resends_nothing(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(ai_tasks, "_BROKER_SCAN_LIMIT", 2)
    r = FakeRedis()
    r.lists["celery"] = [broker_message("ai.process_job", str(uuid.uuid4())) for _ in range(3)]
    assert ai_tasks.job_ids_in_broker(r, "celery") is None  # type: ignore[arg-type]


def test_leftover_work_folders_from_a_killed_worker_are_removed(tmp_path) -> None:  # noqa: ANN001
    left = tmp_path / f"ai-{uuid.uuid4()}-abc"
    left.mkdir()
    (left / "audio.wav").write_bytes(b"RIFF")
    other = tmp_path / "keep-me"
    other.mkdir()
    assert ai_tasks.clean_leftover_work(tmp_path) == 1
    assert not left.exists() and other.exists()
