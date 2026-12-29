"""使用独立测试库，模拟模型和 Redis，验证取消、续跑与终态竞争。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import HTTPException

from app import worker
from app.api import tasks
from app.repositories.user import UserRepository


@pytest.fixture
def queue(store, monkeypatch):
    user = UserRepository(store.dsn).create("tester", "tester@example.org", "unused")
    redis = SimpleNamespace(owner=SimpleNamespace(id=user["id"]), enqueue_job=AsyncMock(return_value=SimpleNamespace(job_id="job")),
                            publish=AsyncMock())
    monkeypatch.setattr(tasks, "get_store", lambda: store)
    monkeypatch.setattr(tasks, "_get_redis", AsyncMock(return_value=redis))
    monkeypatch.setattr(worker, "VectorStore", lambda *_: store)
    monkeypatch.setattr(worker, "_redis_client", lambda: redis)
    monkeypatch.setattr(worker, "_deps", Mock(return_value=(None, None)))
    return redis


async def test_cancel_pending_is_idempotent(store, queue):
    tid = store.create_task("q", "pending", user_id=queue.owner.id)
    assert (await tasks.cancel(tid, queue.owner))["status"] == "cancelled"
    assert (await tasks.cancel(tid, queue.owner))["status"] == "cancelled"
    await worker.run_research_task({}, tid, "q")
    worker._deps.assert_not_called()
    stream = await tasks.task_events(tid, queue.owner, Mock())
    events = [msg.splitlines()[0] async for msg in stream.body_iterator]
    assert events == ["event: snapshot", "event: cancelled", "event: task_end"]
    with pytest.raises(HTTPException) as exc:
        await tasks.resume(tid, queue.owner)
    assert exc.value.status_code == 400


@pytest.mark.parametrize("status", ["failed", "done"])
async def test_cancel_rejects_terminal_tasks(store, queue, status):
    tid = store.create_task("q", status, user_id=queue.owner.id)
    with pytest.raises(HTTPException) as exc:
        await tasks.cancel(tid, queue.owner)
    assert exc.value.status_code == 409
    assert store.get_task(tid, user_id=queue.owner.id)["status"] == status


async def test_cancel_stops_inflight_work_without_retry(store, queue, monkeypatch):
    tid = store.create_task("q", "pending", user_id=queue.owner.id)
    started, stopped = asyncio.Event(), asyncio.Event()

    async def slow_model(**kwargs):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    model = AsyncMock(side_effect=slow_model)
    monkeypatch.setattr(worker, "run_deep_research", model)
    job = asyncio.create_task(worker.run_research_task({}, tid, "q"))
    await asyncio.wait_for(started.wait(), 3)
    await tasks.cancel(tid, queue.owner)
    await asyncio.wait_for(job, 3)
    assert stopped.is_set()
    model.assert_awaited_once()
    queue.publish.assert_not_awaited()
    assert store.get_task(tid, user_id=queue.owner.id)["report"] is None
    assert store.run_status(tid, 0) == "cancelled"


async def test_resume_isolates_old_worker_and_cancel_requests(store, queue, monkeypatch):
    tid = store.create_task("q", "running", user_id=queue.owner.id)
    store.save_checkpoint(tid, "planned", plan={"sub_questions": ["a"]})
    await tasks.cancel(tid, queue.owner, 0)
    assert (await tasks.resume(tid, queue.owner))["run_id"] == 1
    queue.enqueue_job.assert_awaited_once_with("run_research_task", tid, "q", 1)
    assert not store.start_if_pending(tid, 0)
    assert not store.resume_task(tid, 0)

    async def finish_new_run(**kwargs):
        assert kwargs["run_id"] == 1
        assert not store.finish_if_running(tid, run_id=0, report="old")
        store.save_checkpoint(tid, "writing", draft="old", run_id=0)
        assert store.load_checkpoint(tid)["stage"] == "planned"
        with pytest.raises(HTTPException) as exc:
            await tasks.cancel(tid, queue.owner, 0)
        assert exc.value.status_code == 409
        return "new"

    monkeypatch.setattr(worker, "run_deep_research", finish_new_run)
    await worker.run_research_task({}, tid, "q", 1)
    assert store.get_task(tid, user_id=queue.owner.id)["report"] == "new"
    assert store.run_status(tid, 1) == "done"
    assert queue.publish.await_count == 2


async def test_cancel_wins_race_with_report_commit(store, queue, monkeypatch):
    tid = store.create_task("q", "pending", user_id=queue.owner.id)

    async def finish_after_cancel(**kwargs):
        await tasks.cancel(tid, queue.owner)
        return "too late"

    monkeypatch.setattr(worker, "run_deep_research", finish_after_cancel)
    await worker.run_research_task({}, tid, "q")
    assert store.get_task(tid, user_id=queue.owner.id)["report"] is None
    assert store.run_status(tid, 0) == "cancelled"
    queue.publish.assert_not_awaited()


async def test_cancel_at_model_boundary_prevents_next_call(store, queue, monkeypatch):
    tid = store.create_task("q", "pending", user_id=queue.owner.id)
    next_call = AsyncMock()

    async def boundary(**kwargs):
        await tasks.cancel(tid, queue.owner)
        await kwargs["emit"]("trace", {"agent": "planner"})
        await next_call()

    monkeypatch.setattr(worker, "run_deep_research", boundary)
    await worker.run_research_task({}, tid, "q")
    next_call.assert_not_awaited()
    queue.publish.assert_not_awaited()
    assert store.run_status(tid, 0) == "cancelled"
