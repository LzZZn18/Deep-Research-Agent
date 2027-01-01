import asyncio
import time
from uuid import uuid4

from psycopg.types.json import Jsonb

from app.agent.orchestrator import run_deep_research, BudgetExceeded
from app.core.config import get_settings
from app.core.llm.deepseek import DeepSeekProvider
from app.rag.store import VectorStore
from app.tools.fetch import FetchTool
from app.tools.search import SearchTool
from app.tools.vector_search import VectorSearchTool
from .database import database, connect
from .metrics import checks, check_citations, judge


def claim(dsn, rid, generation):
    with connect(dsn) as c:
        run = c.execute("""UPDATE eval_run SET status='running',updated_at=now()
            WHERE id=%s AND generation=%s AND status='queued' RETURNING config""", (rid, generation)).fetchone()
        if not run:
            return None
        items = c.execute("""SELECT id,question,data FROM eval_result
            WHERE run_id=%s AND status='pending' ORDER BY repeat,position""", (rid,)).fetchall()
        return run["config"], items


def active(c, rid, generation):
    return c.execute("""UPDATE eval_run SET updated_at=now()
        WHERE id=%s AND generation=%s AND status='running'""", (rid, generation)).rowcount


def update(dsn, rid, generation, item, status, data, score=None):
    with connect(dsn) as c:
        if not active(c, rid, generation):
            return False
        c.execute("UPDATE eval_result SET status=%s,data=%s,task_id=%s WHERE id=%s AND run_id=%s",
                  (status, Jsonb(data), data.get("task_id"), item, rid))
        if score:
            c.execute("INSERT INTO eval_score VALUES (%s,%s)", (item, Jsonb(score)))
        return True


def finish(dsn, rid, generation):
    with connect(dsn) as c:
        if active(c, rid, generation):
            c.execute("""UPDATE eval_result SET status='failed',data=data || '{"error":"执行中断，可重试"}'
                WHERE run_id=%s AND status IN ('pending','running','judging')""", (rid,))
            c.execute("""UPDATE eval_run SET updated_at=now(), status=CASE WHEN EXISTS (
                SELECT 1 FROM eval_result WHERE run_id=%s AND status IN ('failed','timeout'))
                THEN 'partial' WHEN EXISTS (SELECT 1 FROM eval_result WHERE run_id=%s AND status='cancelled')
                THEN 'cancelled' ELSE 'done' END WHERE id=%s""", (rid, rid, rid))


def start_task(dsn, config, question):
    # 每次研究独立的资料空间，避免跨题、跨账号命中之前的网页缓存。
    name = "eval_" + uuid4().hex
    with connect(dsn) as c:
        owner = c.execute("""INSERT INTO users(username,email,password_hash,is_active)
            VALUES (%s,%s,'!',false) RETURNING id""", (name, name + "@eval.invalid")).fetchone()["id"]
        mode = config["mode"]
        return c.execute("""INSERT INTO research_task(question,user_id,status,started_at,
            research_mode,resolved_mode,research_config) VALUES (%s,%s,'running',now(),%s,%s,%s)
            RETURNING id""", (question, owner, mode, None if mode == "auto" else mode,
                               Jsonb(config["strategy"]))).fetchone()["id"]


def evidence(store, tid):
    with connect(store.dsn) as c:
        return c.execute("""SELECT t.citation_no AS citation_id,s.url,s.title,
            (SELECT left(chunk,700) FROM chunk WHERE source_id=s.id ORDER BY id LIMIT 1) AS excerpt
            FROM task_source t JOIN source s ON s.id=t.source_id WHERE task_id=%s
            ORDER BY t.citation_no""", (tid,)).fetchall()


def collect(store, tid, question, data):
    data["stats"] = store.task_stats(tid)
    data["stats"]["total_tokens"] = data["stats"]["total_tokens"] or (
        data["stats"]["prompt_tokens"] + data["stats"]["completion_tokens"]
    )
    data["trace"] = store.list_trace(tid)
    data["sources"] = evidence(store, tid)
    with connect(store.dsn) as c:
        data["mode"] = c.execute("SELECT resolved_mode FROM research_task WHERE id=%s",
                                 (tid,)).fetchone()["resolved_mode"]
    data["citations"] = check_citations(data.get("report", ""), data["sources"])
    data["checks"] = checks(question, data["mode"], data["trace"], data["citations"])


async def execute(store, config, row, save, embedder, provider, referee):
    cfg = get_settings()
    q = row["question"]
    data = row["data"]
    if not data.get("report"):
        tid = await asyncio.to_thread(start_task, store.dsn, config, q["question"])
        data = {"task_id": tid}
        if not await save("running", data):
            await asyncio.to_thread(store.cancel_task, tid, 0)
            return
        start = time.monotonic()
        status = "done"
        try:
            tools = [SearchTool(cfg.tavily_api_key), FetchTool(store=store, embedder=embedder, task_id=tid),
                     VectorSearchTool(store=store, embedder=embedder, task_id=tid)]
            report = await asyncio.wait_for(run_deep_research(
                provider, store, tools, q["question"], tid, cfg.max_sub_questions,
                cfg.max_critic_rounds, cfg.researcher_steps), config["timeout"])
            if not report.strip():
                raise ValueError("空报告")
            data["report"] = report
        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except TimeoutError:
            status, data["error"] = "timeout", "研究超时"
        except Exception as exc:
            status = "failed"
            data["error"] = "超出 Token 预算" if isinstance(exc, BudgetExceeded) else f"研究失败（{type(exc).__name__}）"
        finally:
            data["elapsed_s"] = round(time.monotonic() - start, 2)
            await asyncio.to_thread(store.finish_if_running, tid, "failed" if status == "timeout" else status,
                                    report=data.get("report"))
        await asyncio.to_thread(collect, store, tid, q, data)
        if status != "done":
            await save(status, data)
            return
    score = None
    if config["judge"]:
        data.pop("error", None)
        data["judge_usage"] = {}
        if not await save("judging", data):
            return
        try:
            score = await asyncio.wait_for(judge(referee, q, data["sources"][:20], data["report"],
                                                 data["judge_usage"]), cfg.llm_timeout * 2)
        except Exception as exc:
            data["error"] = f"裁判评分失败（{type(exc).__name__}），重试将复用报告"
            await save("failed", data)
            return
    await save("done", data, score)


def models(config, load_models):
    embedder, _ = load_models()
    cfg = get_settings()

    def provider(name):
        return DeepSeekProvider(cfg.deepseek_api_key, cfg.deepseek_base_url, name, cfg.llm_timeout, cfg.llm_retries)
    return embedder, provider(config["model"]), provider(config["judge_model"])


async def run_evaluation(ctx, rid, generation):
    dsn = await asyncio.to_thread(database)
    claimed = await asyncio.to_thread(claim, dsn, rid, generation)
    if not claimed:
        return
    config, rows = claimed
    store = VectorStore(dsn, get_settings().embedding_dim)
    slots = asyncio.Semaphore(config["concurrency"])

    async def one(row, dependencies):
        async def save(status, data, score=None):
            return await asyncio.to_thread(update, dsn, rid, generation, row["id"], status, data, score)
        async with slots:
            if not await save("running", row["data"]):
                return
            try:
                await execute(store, config, row, save, *dependencies)
            except Exception as exc:
                await save("failed", dict(row["data"], error=f"执行异常（{type(exc).__name__}）"))

    async def batch():
        dependencies = await asyncio.to_thread(models, config, ctx.get("load_models"))
        async with asyncio.TaskGroup() as group:
            for row in rows:
                group.create_task(one(row, dependencies))

    def heartbeat():
        with connect(dsn) as c:
            return active(c, rid, generation)

    job = asyncio.create_task(batch())
    try:
        while not job.done():
            await asyncio.wait({job}, timeout=1)
            if not await asyncio.to_thread(heartbeat):
                return
        await job
    finally:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        await asyncio.to_thread(finish, dsn, rid, generation)
