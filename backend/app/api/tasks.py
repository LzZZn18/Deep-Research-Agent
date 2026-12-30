import asyncio
import json

import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.core.dependencies import Auth, CurrentUser, get_store
from app.core.research_strategy import HistoryMode, snapshot
from app.schemas.research import FavoriteUpdate, ResearchRequest

router = APIRouter()

_redis_pool = None
_redis_lock = asyncio.Lock()


async def _get_redis(settings: Settings):
    """懒加载的 arq Redis 连接池（进程内复用）。"""
    global _redis_pool
    if _redis_pool is None:
        async with _redis_lock:
            if _redis_pool is None:
                _redis_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    return _redis_pool


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _enqueue(store, settings, task_id, question, run_id):
    try:
        redis = await _get_redis(settings)
        job = await redis.enqueue_job("run_research_task", task_id, question, run_id)
        return {"task_id": task_id, "job_id": job.job_id, "run_id": run_id}
    except Exception as exc:
        await asyncio.to_thread(store.fail_pending, task_id, run_id)
        raise HTTPException(status_code=503, detail="任务入队失败，请稍后重试") from exc


@router.post("/research")
async def research(req: ResearchRequest, principal: CurrentUser, settings: Settings = Depends(get_settings)):
    if not settings.deepseek_api_key:
        raise HTTPException(status_code=400, detail="DEEPSEEK_API_KEY 未配置，请在 backend/.env 中填写")
    if not settings.tavily_api_key:
        raise HTTPException(status_code=400, detail="TAVILY_API_KEY 未配置，请在 backend/.env 中填写")

    store = await asyncio.to_thread(get_store)
    task_id = await asyncio.to_thread(
        store.create_task, req.question, "pending", user_id=principal.id,
        research_mode=req.research_mode, research_config=snapshot(req.research_mode, req.options),
    )

    return await _enqueue(store, settings, task_id, req.question, 0)


@router.post("/tasks/{task_id}/resume")
async def resume(task_id: int, principal: CurrentUser, settings: Settings = Depends(get_settings)):
    store = await asyncio.to_thread(get_store)

    # 校验：任务存在、未完成/未在跑、且存在可恢复的检查点
    task = await asyncio.to_thread(store.get_task, task_id, user_id=principal.id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if task["status"] == "done":
        raise HTTPException(status_code=409, detail="任务已完成，无需续跑")
    if task["status"] in ("pending", "running"):
        raise HTTPException(status_code=409, detail="任务正在进行中，无需续跑")
    cp = await asyncio.to_thread(store.load_checkpoint, task_id)
    if cp is None:
        raise HTTPException(status_code=400, detail="该任务没有可恢复的检查点")

    if not await asyncio.to_thread(store.resume_task, task_id, task["run_id"]):
        raise HTTPException(status_code=409, detail="任务状态已改变，请刷新后重试")
    return await _enqueue(store, settings, task_id, task["question"], task["run_id"] + 1)


@router.post("/tasks/{task_id}/cancel")
async def cancel(task_id: int, principal: CurrentUser, run_id: int | None = None):
    store = await asyncio.to_thread(get_store)
    task = await asyncio.to_thread(store.get_task, task_id, user_id=principal.id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    if run_id is None:
        run_id = task["run_id"]
    changed = await asyncio.to_thread(store.cancel_task, task_id, run_id)
    if not changed and await asyncio.to_thread(store.run_status, task_id, run_id) != "cancelled":
        raise HTTPException(status_code=409, detail="任务已结束或已续跑，无法取消该轮研究")
    return {"status": "cancelled", "run_id": run_id}


@router.get("/tasks/{task_id}/events")
async def task_events(task_id: int, principal: CurrentUser, auth: Auth, settings: Settings = Depends(get_settings)):
    """快照 + 同轮次实时事件。定期核对终态，避免漏掉订阅前的结束或排队时的取消。"""
    store = await asyncio.to_thread(get_store)
    task = await get_task(task_id, principal)
    run_id = task["run_id"]

    async def event_stream():
        yield _sse("snapshot", task)
        status = task["status"]
        if status in ("pending", "running"):
            async with aioredis.from_url(settings.redis_url, decode_responses=True) as redis:
                async with redis.pubsub() as pubsub:
                    await pubsub.subscribe(f"task:{task_id}:{run_id}")
                    loop = asyncio.get_running_loop()
                    check_at = 0
                    while True:
                        if loop.time() >= check_at:
                            if not await asyncio.to_thread(auth.still_active, principal):
                                return
                            status = await asyncio.to_thread(store.run_status, task_id, run_id)
                            if status not in ("pending", "running"):
                                break
                            check_at = loop.time() + 2
                        msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=2)
                        if msg:
                            data = json.loads(msg["data"])
                            yield _sse(data["event"], data["data"])
                            if data["event"] == "task_end":
                                return
        if status == "done":
            result = await asyncio.to_thread(store.get_task, task_id, user_id=principal.id)
            if result:
                yield _sse("answer", {"content": result["report"] or ""})
        elif status == "failed":
            yield _sse("error", {"message": "研究失败，请重试或从断点恢复"})
        else:
            # 本轮次已取消，可能已在另一个窗口续跑。
            status = "cancelled"
            yield _sse("cancelled", {})
        yield _sse("task_end", {"status": status})

    headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=headers)


@router.get("/queue/stats")
async def queue_stats(principal: CurrentUser):
    """只返回当前用户的任务计数，不暴露全局队列长度。"""
    store = await asyncio.to_thread(get_store)
    counts = await asyncio.to_thread(store.task_status_counts, principal.id)
    return {"queue_length": counts.get("pending", 0), "tasks": counts}


@router.get("/tasks")
async def list_tasks(
    principal: CurrentUser,
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=100),
    q: str = Query("", max_length=200),
    favorites_only: bool = False,
    mode: HistoryMode | None = None,
):
    store = await asyncio.to_thread(get_store)
    # 无参数调用保留原有的数组格式。
    if page is None and page_size is None and not q and not favorites_only and not mode:
        return await asyncio.to_thread(store.list_tasks, principal.id)
    return await asyncio.to_thread(
        store.task_history, principal.id, page or 1, page_size or 10, q.strip(), favorites_only, mode,
    )


@router.put("/tasks/{task_id}/favorite")
async def favorite(task_id: int, data: FavoriteUpdate, principal: CurrentUser):
    store = await asyncio.to_thread(get_store)
    if not await asyncio.to_thread(store.set_favorite, task_id, principal.id, data.is_favorite):
        raise HTTPException(404, "任务不存在")
    return {"is_favorite": data.is_favorite}


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: int, principal: CurrentUser):
    store = await asyncio.to_thread(get_store)
    result = await asyncio.to_thread(store.delete_history, task_id, principal.id)
    if result == "missing":
        raise HTTPException(404, "任务不存在")
    if result == "active":
        raise HTTPException(409, "请先取消正在排队或执行的研究")
    return {"deleted": True}


@router.get("/tasks/lookup")
async def lookup_task(question: str, principal: CurrentUser):
    store = await asyncio.to_thread(get_store)
    task = await asyncio.to_thread(store.find_done_task, question, principal.id)
    return {"task": task}


@router.get("/tasks/{task_id}")
async def get_task(task_id: int, principal: CurrentUser):
    store = await asyncio.to_thread(get_store)
    task = await asyncio.to_thread(store.get_task, task_id, user_id=principal.id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    task["stats"] = await asyncio.to_thread(store.task_stats, task_id)
    task["trace"] = await asyncio.to_thread(store.list_trace, task_id)
    cp = await asyncio.to_thread(store.load_checkpoint, task_id)
    task["plan"] = cp.get("plan") if cp else {}
    task["findings"] = cp.get("findings") if cp else []
    task["critic_rounds"] = cp.get("critic_rounds") if cp else []
    task["stage"] = cp.get("stage") if cp else None
    return task
