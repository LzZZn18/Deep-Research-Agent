import asyncio
from typing import Literal, Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from psycopg.types.json import Jsonb

from app.api import tasks
from app.core.dependencies import CurrentUser, Auth
from app.core.config import get_settings
from app.core.research_strategy import snapshot
from app.evaluation.database import database, connect, get_run, datasets, put_questions, results
from app.evaluation.models import Dataset, Experiment, fingerprint
from app.rag.store import VectorStore

router = APIRouter(prefix="/evaluations", tags=["评测中心"])
DB = Annotated[str, Depends(database)]


@router.get("")
def index(principal: CurrentUser, dsn: DB):
    settings = get_settings()
    with connect(dsn) as c:
        sets = datasets(c, principal.id)
        runs = c.execute("""SELECT r.id,r.name,r.status,r.created_at,r.config,
            count(*) AS total,count(*) FILTER (WHERE t.status='done') AS done,
            round(avg((s.body->>'total')::numeric),2) AS score
            FROM eval_run r JOIN eval_result t ON r.id=t.run_id
            LEFT JOIN eval_score s ON s.result_id=t.id WHERE r.owner=%s
            GROUP BY r.id ORDER BY r.id DESC""", (principal.id,)).fetchall()
    return dict(datasets=sets, runs=runs, model=settings.deepseek_model,
                judge_model=settings.eval_judge_model or settings.deepseek_model)


@router.post("/datasets")
def create_dataset(body: Dataset, principal: CurrentUser, dsn: DB):
    with connect(dsn) as c:
        row = c.execute("INSERT INTO eval_dataset(owner,name) VALUES (%s,%s) RETURNING id",
                        (principal.id, body.name)).fetchone()
        put_questions(c, row["id"], 1, body.questions)
        return row


@router.put("/datasets/{did}")
def edit_dataset(did: int, body: Dataset, principal: CurrentUser, dsn: DB):
    with connect(dsn) as c:
        row = c.execute("""UPDATE eval_dataset SET name=%s,version=version+1
            WHERE id=%s AND owner=%s AND version=%s AND NOT deleted RETURNING id,version""",
                        (body.name, did, principal.id, body.version)).fetchone()
        if not row:
            raise HTTPException(409, "题集已变更，请刷新后再试")
        put_questions(c, did, row["version"], body.questions)
        return row


@router.delete("/datasets/{did}")
def delete_dataset(did: int, principal: CurrentUser, dsn: DB):
    with connect(dsn) as c:
        if not c.execute("UPDATE eval_dataset SET deleted=true WHERE id=%s AND owner=%s AND NOT deleted",
                         (did, principal.id)).rowcount:
            raise HTTPException(404, "题集不存在")
    return {"deleted": True}


def prepare(dsn, uid, body):
    cfg = get_settings()
    if not cfg.deepseek_api_key or not cfg.tavily_api_key:
        raise HTTPException(400, "请先配置模型和搜索服务密钥")
    with connect(dsn) as c:
        dataset = c.execute("""SELECT name FROM eval_dataset WHERE id=%s AND owner=%s AND version=%s
            AND NOT deleted FOR SHARE""", (body.dataset_id, uid, body.version)).fetchone()
        if not dataset:
            raise HTTPException(409, "评测集已变更，请刷新")
        config = dict(body.model_dump(), dataset=dataset["name"], model=cfg.deepseek_model,
                      judge_model=cfg.eval_judge_model or cfg.deepseek_model,
                      strategy=snapshot(body.mode, body.options), timeout=cfg.task_timeout,
                      budget=cfg.token_budget, code=fingerprint(),
                      prompts=fingerprint("agent/prompts.py", "core/research_strategy.py", "evaluation/metrics.py"))
        rid = c.execute("INSERT INTO eval_run(owner,name,config) VALUES (%s,%s,%s) RETURNING id",
                        (uid, body.name, Jsonb(config))).fetchone()["id"]
        c.execute("""INSERT INTO eval_result(run_id,position,repeat,question)
            SELECT %s,position,n,body FROM eval_question CROSS JOIN generate_series(1,%s) n
            WHERE dataset_id=%s AND version=%s""", (rid, body.repeats, body.dataset_id, body.version))
        return rid, 0


def transition(dsn, uid, rid, action, item=None):
    with connect(dsn) as c:
        run = get_run(c, uid, rid, lock=True)
        current = run["status"]
        if action == "cancel" and current not in ("queued", "running"):
            raise HTTPException(409, "任务已经结束")
        if action != "cancel" and current in ("running", "queued") and not run["stale"]:
            raise HTTPException(409, "任务正在运行")
        if current in ("running", "queued") and action == "retry":
            raise HTTPException(409, "请先恢复中断任务")
        # 锁定运行代次后结算已完成调用，取消和中断恢复均保留已发生的费用。
        if current in ("running", "queued"):
            store = VectorStore(dsn, get_settings().embedding_dim)
            for row in c.execute("""SELECT id,task_id FROM eval_result WHERE run_id=%s
                    AND status='running' AND task_id IS NOT NULL AND NOT (data ? 'report')""", (rid,)).fetchall():
                store.cancel_task(row["task_id"], 0)
                c.execute("UPDATE eval_result SET data=jsonb_set(data,'{stats}',%s) WHERE id=%s",
                          (Jsonb(store.task_stats(row["task_id"])), row["id"]))
        if action == "cancel":
            c.execute("""UPDATE eval_result SET status='cancelled' WHERE run_id=%s
                         AND status IN ('pending','running','judging')""", (rid,))
            target = "cancelled"
        else:
            if action == "resume":
                item = None
                states = ["cancelled", "running", "pending", "judging"]
            else:
                states = ["failed", "timeout"]
            changed = c.execute("""UPDATE eval_result SET status='pending',
                previous=previous || jsonb_build_array(jsonb_build_object('status',status,'data',data)),
                data=CASE WHEN data ? 'report' THEN data - 'error' - 'judge_usage' ELSE '{}' END
                WHERE run_id=%s AND status=ANY(%s) AND id=coalesce(%s,id)""", (rid, states, item))
            if not changed.rowcount:
                raise HTTPException(409, "没有符合条件的题目")
            target = "queued"
        c.execute("""UPDATE eval_run SET status=%s,generation=generation+1,updated_at=now()
                     WHERE id=%s""", (target, rid))
        return rid, run["generation"] + 1


async def enqueue(dsn, rid, generation):
    try:
        pool = await tasks._get_redis(get_settings())
        job = await pool.enqueue_job("run_evaluation", rid, generation, _job_id=f"eval:{rid}:{generation}")
        if not job:
            raise RuntimeError()
    except Exception as exc:
        def failed():
            with connect(dsn) as c:
                c.execute("""UPDATE eval_run SET status='interrupted'
                    WHERE id=%s AND generation=%s AND status='queued'""", (rid, generation))
        await asyncio.to_thread(failed)
        raise HTTPException(503, "入队失败，可从评测记录继续") from exc
    return {"id": rid}


@router.post("/runs")
async def start(body: Experiment, principal: CurrentUser, dsn: DB):
    args = await asyncio.to_thread(prepare, dsn, principal.id, body)
    return await enqueue(dsn, *args)


@router.post("/runs/{rid}/{action}")
async def control(rid: int, action: Literal["cancel", "resume", "retry"], principal: CurrentUser,
                  dsn: DB, item: int | None = None):
    args = await asyncio.to_thread(transition, dsn, principal.id, rid, action, item)
    if action == "cancel":
        return {"id": rid}
    return await enqueue(dsn, *args)


def report(dsn, uid, rid, full):
    with connect(dsn) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        run = get_run(c, uid, rid)
        run.pop("owner")
        run["items"] = results(c, rid, full)
        return run


@router.get("/runs/{rid}")
def detail(rid: int, principal: CurrentUser, dsn: DB):
    return report(dsn, principal.id, rid, True)


@router.get("/runs/{rid}/events")
async def events(rid: int, principal: CurrentUser, auth: Auth, dsn: DB):
    await asyncio.to_thread(report, dsn, principal.id, rid, False)

    async def stream():
        while await asyncio.to_thread(auth.still_active, principal):
            run = await asyncio.to_thread(report, dsn, principal.id, rid, False)
            yield tasks._sse("progress", dict(status=run["status"], stale=run["stale"], updated_at=run["updated_at"].isoformat(), items=run["items"]))
            if run["status"] not in ("running", "queued"):
                return
            await asyncio.sleep(2)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
