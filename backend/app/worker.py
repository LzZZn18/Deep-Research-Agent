"""后台 worker：从 Redis 队列取研究任务，跑流水线并落库。

阶段2：通过 Redis pub/sub 把进度事件实时发布到 ``task:{id}:{run_id}`` 频道，
后端 SSE 端点订阅该频道转发给前端。
"""

import asyncio
import json
import threading

import redis.asyncio as aioredis
from arq.connections import RedisSettings
from arq.worker import Worker, func
from app.evaluation.runner import run_evaluation

from app.agent.orchestrator import run_deep_research
from app.core.config import get_settings
from app.core.llm.deepseek import DeepSeekProvider
from app.rag.embedding import FastEmbedEmbedder
from app.rag.store import VectorStore
from app.tools.fetch import FetchTool
from app.tools.search import SearchTool
from app.tools.vector_search import VectorSearchTool

_settings = get_settings()
_embedder = None
_provider = None
_redis = None
_model_lock = threading.Lock()


def _redis_client() -> aioredis.Redis:
    """进程内复用发布用的 Redis 连接。"""
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(_settings.redis_url, decode_responses=True)
    return _redis


def _load_models():
    # 取消 to_thread 的等待不会中断已在运行的线程，锁须由加载线程持有。
    with _model_lock:
        return _deps()


def _deps():
    """进程内复用 embedder/provider（embedder 加载模型较慢，只加载一次）。"""
    global _embedder, _provider
    if _embedder is None:
        _provider = DeepSeekProvider(
            api_key=_settings.deepseek_api_key,
            base_url=_settings.deepseek_base_url,
            model=_settings.deepseek_model,
            timeout=_settings.llm_timeout,
            retries=_settings.llm_retries,
        )
        _embedder = FastEmbedEmbedder(_settings.embedding_model, _settings.embedding_dim)
    return _embedder, _provider


async def run_research_task(ctx, task_id: int, question: str, run_id: int = 0) -> None:
    """只认领当前轮次。排队中取消的任务无需加载模型。"""
    store = VectorStore(_settings.db_url, _settings.embedding_dim)
    if not await asyncio.to_thread(store.start_if_pending, task_id, run_id):
        return

    channel = f"task:{task_id}:{run_id}"

    class RunStopped(Exception):
        """本轮已取消或被替代，直接退出，无需重试。"""

    async def emit(event: str, data: dict) -> None:
        """把进度事件发布到 Redis 频道，由后端 SSE 端点转发给前端。"""
        # 模型或工具返回后，先检查是否仍可继续，避免等待下次定时检查才停。
        if event in ("plan", "trace", "tool_call", "critic_start", "writer_rewrite"):
            if await asyncio.to_thread(store.run_status, task_id, run_id) != "running":
                raise RunStopped
        await _redis_client().publish(
            channel, json.dumps({"event": event, "data": data})
        )

    async def research():
        embedder, provider = await asyncio.to_thread(_load_models)
        tools = [
            SearchTool(api_key=_settings.tavily_api_key),
            FetchTool(store=store, embedder=embedder, task_id=task_id),
            VectorSearchTool(store=store, embedder=embedder, task_id=task_id),
        ]
        for attempt in range(_settings.task_retries + 1):
            if await asyncio.to_thread(store.run_status, task_id, run_id) != "running":
                return None
            try:
                return await asyncio.wait_for(
                    run_deep_research(
                        provider=provider, store=store, tools=tools, question=question,
                        task_id=task_id, run_id=run_id, emit=emit,
                        max_sub_questions=_settings.max_sub_questions,
                        max_critic_rounds=_settings.max_critic_rounds,
                        researcher_steps=_settings.researcher_steps,
                    ),
                    timeout=_settings.task_timeout,
                )
            except RunStopped:
                return None
            except asyncio.TimeoutError:
                message = f"研究超时（超过 {_settings.task_timeout:g}s）"
            except Exception as exc:
                message = f"研究失败：{exc}"
            if attempt == _settings.task_retries:
                raise RuntimeError(message)
            await emit("notice", {"message": f"{message}，正在从断点自动重试（第 {attempt + 1}/{_settings.task_retries} 次）…"})
            await asyncio.sleep(2)

    # 不依赖浏览器连接或瞬时 Pub/Sub 消息。等待模型响应、重试退避期间也可中断。
    job = asyncio.create_task(research())
    try:
        while not job.done():
            done, _ = await asyncio.wait({job}, timeout=0.5)
            if not done and await asyncio.to_thread(store.run_status, task_id, run_id) != "running":
                return
        content = job.result()
        if content is None:
            return
        status, event, data = "done", "answer", {"content": content}
    except Exception as exc:
        content = None
        status, event, data = "failed", "error", {"message": str(exc)}
    finally:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)

    if await asyncio.to_thread(store.finish_if_running, task_id, status, run_id=run_id, report=content):
        await emit(event, data)
        await emit("task_end", {"status": status})


async def on_startup(_ctx) -> None:
    """worker 启动时清理卡在 running 的僵尸任务（上次硬停遗留）。"""
    _ctx["load_models"] = _load_models
    store = VectorStore(_settings.db_url, _settings.embedding_dim)
    await asyncio.to_thread(store.init_schema)
    n = await asyncio.to_thread(store.fail_stale_running)
    if n:
        print(f"[worker] 清理了 {n} 个卡在 running 的僵尸任务")


if __name__ == "__main__":
    Worker(
        functions=[run_research_task, func(run_evaluation, timeout=604800)],
        redis_settings=RedisSettings.from_dsn(_settings.redis_url),
        max_jobs=_settings.worker_concurrency,
        job_timeout=int(_settings.task_timeout) + 60,
        on_startup=on_startup,
    ).run()
