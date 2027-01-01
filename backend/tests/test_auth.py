"""独立测试库和随机 Redis 前缀，研究任务只模拟入队。"""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from redis import Redis
from pydantic import SecretStr

from app.api import tasks
from app.core.auth import AuthService, COOKIE, hasher
from app.core.config import get_settings
from app.core.dependencies import get_auth
from app.main import app
from app.repositories.user import UserRepository


@pytest.fixture
async def client(store, monkeypatch):
    cfg = get_settings().model_copy(update={
        "db_url": store.dsn, "jwt_secret": SecretStr(uuid4().hex),
        "deepseek_api_key": "test", "tavily_api_key": "test", "cookie_secure": False,
    })
    redis = Redis.from_url(cfg.redis_url, decode_responses=True)
    prefix = f"deepresearch:test:{uuid4().hex}:"
    auth = AuthService(cfg, UserRepository(store.dsn), redis, prefix)
    app.dependency_overrides[get_auth] = lambda: auth
    app.dependency_overrides[get_settings] = lambda: cfg
    monkeypatch.setattr(tasks, "get_store", lambda: store)
    queue = SimpleNamespace(enqueue_job=AsyncMock(return_value=SimpleNamespace(job_id="job")))
    monkeypatch.setattr(tasks, "_get_redis", AsyncMock(return_value=queue))
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
            headers={"X-Requested-With": "DeepResearch"},
        ) as api:
            yield api
    finally:
        app.dependency_overrides.clear()
        for key in redis.scan_iter(match=prefix + "*"):
            redis.delete(key)
        redis.close()


async def register(client, name="Alice"):
    result = await client.post("/api/auth/register", json={
        "username": name, "email": name + "@example.org", "password": "test-pass-1",
    })
    assert result.status_code == 201, result.text
    assert "httponly" in result.headers["set-cookie"].lower()
    assert "password" not in result.text
    data = result.json()
    client.headers["Authorization"] = "Bearer " + data["access_token"]
    return data["user"]["id"]


async def test_register_login_profile_and_password(client, store):
    uid = await register(client)
    repo = UserRepository(store.dsn)
    assert hasher.verify(repo.active(uid, 0)["password_hash"], "test-pass-1")
    duplicate = {"username": "alice", "email": "other@example.org", "password": "test-pass-1"}
    assert (await client.post("/api/auth/register", json=duplicate)).status_code == 409
    duplicate.update(username="Other", email="ALICE@example.org")
    assert (await client.post("/api/auth/register", json=duplicate)).status_code == 409
    assert (await client.get("/api/auth/me")).json()["id"] == uid
    updated = await client.put("/api/auth/profile", json={"username": "小明", "email": "new@example.org"})
    assert updated.json()["username"] == "小明"
    first_access = client.headers["Authorization"]
    for identifier in ("小明", "NEW@example.org"):
        login = await client.post("/api/auth/login", json={"identifier": identifier, "password": "test-pass-1"})
        assert login.status_code == 200
    second_cookie = client.cookies.get(COOKIE)
    change = {"current_password": "wrong", "new_password": "changed-2"}
    assert (await client.put("/api/auth/password", json=change)).status_code == 400
    change["current_password"] = "test-pass-1"
    assert (await client.put("/api/auth/password", json=change)).status_code == 200
    for token in (first_access, "Bearer " + login.json()["access_token"]):
        assert (await client.get("/api/auth/me", headers={"Authorization": token})).status_code == 401
    assert (await client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={second_cookie}"})).status_code == 401
    assert (await client.post("/api/auth/login", json={"identifier": "小明", "password": "changed-2"})).status_code == 200


async def test_refresh_rotation_logout_and_rate_limit(client):
    await register(client)
    original = client.cookies.get(COOKIE)
    assert (await client.post("/api/auth/refresh", headers={"X-Requested-With": ""})).status_code == 403
    assert (await client.post("/api/auth/refresh")).status_code == 200
    assert client.cookies.get(COOKIE) != original
    assert (await client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={original}"})).status_code == 401
    assert (await client.post("/api/auth/logout")).status_code == 200
    assert COOKIE not in client.cookies
    assert (await client.get("/api/auth/me")).status_code == 401
    for _ in range(11):
        result = await client.post("/api/auth/login", json={"identifier": "alice", "password": "wrong"})
    assert result.status_code == 429


async def test_user_scope_and_legacy_tasks(client, store):
    legacy = store.create_task("legacy", "done")
    assert (await client.get("/api/tasks")).status_code == 401
    assert (await client.post("/api/research", json={"question": "hello"})).status_code == 401
    uid = await register(client)
    assert (await client.get(f"/api/tasks/{legacy}")).status_code == 404
    result = await client.post("/api/research", json={"question": "hello"})
    tid = result.json()["task_id"]
    assert store.get_task(tid, user_id=uid)["status"] == "pending"
    assert (await client.post(f"/api/tasks/{tid}/cancel")).status_code == 200
    done = store.create_task("report", "done", user_id=uid)
    assert "event: snapshot" in (await client.get(f"/api/tasks/{done}/events")).text
    assert (await client.get("/api/tasks/lookup?question=report")).json()["task"]["id"] == done
    bob = await register(client, "Bob")
    assert (await client.get("/api/tasks")).json() == []
    assert (await client.get("/api/tasks/lookup?question=report")).json()["task"] is None
    assert (await client.get("/api/queue/stats")).json() == {"queue_length": 0, "tasks": {}}
    for method, suffix in [("GET", ""), ("GET", "/events"), ("POST", "/cancel"), ("POST", "/resume")]:
        assert (await client.request(method, f"/api/tasks/{tid}{suffix}")).status_code == 404

    other = store.create_task("bob", user_id=bob)
    url = "https://example.org/article"
    vec = [1.0] * store.dim
    store.add_source(done, url, "Alice", ["alice content"], [vec])
    cached = store.get_source(url, done)
    store.link_source(tid, cached["id"])
    assert store.get_source(url, other) is None
    assert store.search_library(other, vec) == []
    with pytest.raises(ValueError):
        store.link_source(other, cached["id"])
    store.add_source(other, url, "Bob", ["bob content"], [vec])
    assert store.search(done, vec)[0]["chunk"] == "alice content"
    assert store.search(other, vec)[0]["chunk"] == "bob content"


async def test_parallel_refresh_and_disabled_account(client, store):
    uid = await register(client)
    cookie = {"Cookie": f"{COOKIE}={client.cookies.get(COOKIE)}"}
    attempts = await asyncio.gather(*[
        client.post("/api/auth/refresh", headers=cookie) for _ in range(2)
    ])
    assert sorted(result.status_code for result in attempts) == [200, 401]
    with store._connect() as conn:
        conn.execute("UPDATE users SET is_active = false WHERE id = %s", (uid,))
    assert (await client.get("/api/tasks")).status_code == 401
    assert (await client.post("/api/auth/refresh")).status_code == 401


async def test_registration_errors_hide_password(client):
    result = await client.post("/api/auth/register", json={
        "username": "小明", "email": "alice@example.org", "password": "short",
    })
    assert result.status_code == 422
    assert "short" not in result.text
    assert "密码" in result.json()["detail"]


def test_legacy_schema_upgrade_preserves_records(store):
    # 在独立测试库的空表中还原旧版约束，验证升级可重复执行。
    tid = store.create_task("历史任务", "done")
    store.save_report(tid, "历史报告")
    url = "https://example.org/legacy"
    store.add_source(tid, url, "历史来源", [], [])
    with store._connect() as conn:
        conn.execute("ALTER TABLE source DROP COLUMN user_id")
        conn.execute("ALTER TABLE source ADD CONSTRAINT source_url_key UNIQUE (url)")
        conn.execute("ALTER TABLE research_task DROP COLUMN user_id")
    store.init_schema()
    store.init_schema()
    assert store.get_task(tid)["report"] == "历史报告"
    assert store.get_source(url, tid)["title"] == "历史来源"
    first = UserRepository(store.dsn).create("first", "first@example.org", "unused")
    assert store.get_task(tid, user_id=first["id"]) is None
    owned = store.create_task("新任务", user_id=first["id"])
    assert store.get_source(url, owned) is None
    store.add_source(owned, url, "新来源", [], [])
    assert store.get_source(url, tid)["title"] == "历史来源"


async def test_history_page_search_favorite_delete(client, store):
    uid = await register(client)
    ids = [store.create_task(f"历史问题 {i}", "done", user_id=uid) for i in range(12)]
    store.save_report(ids[0], "报告内的 DeepSearch_100%")
    store.save_report(ids[1], "DeepSearchA1000")
    with store._connect() as conn:
        conn.execute("UPDATE research_task SET created_at = now() WHERE user_id = %s", (uid,))

    first = (await client.get("/api/tasks?page=1")).json()
    assert (first["total"], first["pages"], len(first["items"])) == (12, 2, 10)
    second = (await client.get("/api/tasks?page=2")).json()
    assert [t["id"] for t in second["items"]] == [ids[1], ids[0]]
    assert (await client.get("/api/tasks?page=0")).status_code == 422
    assert (await client.get("/api/tasks?page_size=101")).status_code == 422
    for term in ["deepsearch_100%", "历史问题 0", "%", "_"]:
        data = (await client.get("/api/tasks", params={"q": term})).json()
        assert [item["id"] for item in data["items"]] == [ids[0]]
        assert "report" not in data["items"][0]

    path = f"/api/tasks/{ids[0]}"
    for favorite in [True, True, False, True]:
        result = await client.put(path + "/favorite", json={"is_favorite": favorite})
        assert result.json() == {"is_favorite": favorite}
        assert (await client.get(path)).json()["is_favorite"] == favorite
        favs = (await client.get("/api/tasks?favorites_only=true&q=DeepSearch")).json()
        assert favs["total"] == int(favorite)
    assert (await client.delete(path)).status_code == 200
    assert (await client.get(path)).status_code == 404
    assert (await client.get("/api/tasks/lookup", params={"question": "历史问题 0"})).json()["task"] is None
    assert (await client.get("/api/tasks?favorites_only=true")).json()["items"] == []
    assert (await client.delete(f"/api/tasks/{ids[1]}")).status_code == 200
    assert (await client.get("/api/tasks?page=2")).json()["page"] == 1
    assert (await client.get("/api/queue/stats")).json()["tasks"] == {"done": 10}


async def test_history_permissions_and_active_tasks(client, store):
    uid = await register(client)
    for status in ["pending", "running"]:
        tid = store.create_task("active", status, user_id=uid)
        assert (await client.delete(f"/api/tasks/{tid}")).status_code == 409
    tid = store.create_task("cancelled", "cancelled", user_id=uid)
    assert (await client.delete(f"/api/tasks/{tid}")).status_code == 200
    assert not store.resume_task(tid, 0)
    private = store.create_task("个人历史", "done", user_id=uid)
    path = f"/api/tasks/{private}"
    assert (await client.put(path + "/favorite", json={"is_favorite": True})).status_code == 200
    await register(client, "Bob")
    assert (await client.get("/api/tasks?q=个人历史&favorites_only=true")).json()["total"] == 0
    assert (await client.put(path + "/favorite", json={"is_favorite": False})).status_code == 404
    assert (await client.delete(path)).status_code == 404
    assert store.get_task(private, user_id=uid)["is_favorite"] is True


async def test_usage_periods_details_and_scope(client, store):
    url = "/api/users/usage"
    assert (await client.get(url)).status_code == 401
    uid = await register(client)
    first = store.create_task("保留的问题", "done", user_id=uid)
    second = store.create_task("不要显示的标题", "failed", user_id=uid)

    def trace(tid, agent, kind, tokens):
        store.add_trace(tid, agent, kind, "", "", "", tokens, 2, tokens + 2, 0.000124, 50)

    trace(first, "planner", "llm", 8)
    with store._connect() as conn:
        conn.execute(
            "UPDATE task_trace SET created_at = date_trunc('month', now(), 'Asia/Shanghai') "
            "- interval '1 second' WHERE task_id = %s", (first,),
        )
    trace(first, "writer", "llm", 18)
    trace(first, "writer", "tool", 1000)
    trace(second, "planner", "llm", 28)
    store.delete_history(second, uid)

    result = await client.get(url, params={"page_size": 1})
    assert result.status_code == 200
    assert result.headers["cache-control"] == "private, no-store"
    page = result.json()
    assert page["summary"]["total_tokens"] == 60
    assert page["summary"]["prompt_tokens"] == 54
    assert page["summary"]["completion_tokens"] == 6
    assert float(page["summary"]["cost"]) == pytest.approx(0.000372)
    assert {row["agent"]: row["total_tokens"] for row in page["agents"]} == {"planner": 40, "writer": 20}
    assert page["has_more"] and len(page["items"]) == 1
    assert page["items"][0]["task_id"] is None
    assert page["items"][0]["question"] is None
    page2 = (await client.get(url + "?page_size=1&page=2")).json()
    assert page2["items"][0]["task_id"] == first
    assert page2["items"][0]["total_tokens"] == 30
    assert page2["summary"] == page["summary"]
    assert not page2["has_more"]
    for period in ["month", "today"]:
        data = (await client.get(url, params={"period": period})).json()
        assert data["summary"]["total_tokens"] == 50
        assert sum(row["total_tokens"] for row in data["items"]) == 50
    assert (await client.get(url + "?page=0")).status_code == 422
    assert (await client.get(url + "?period=invalid")).status_code == 422

    await register(client, "Bob")
    empty = (await client.get(url)).json()
    assert empty["summary"]["total_tokens"] == 0
    assert not empty["items"] and not empty["agents"]


async def test_logout_all_revokes_both_sessions(client):
    await register(client)
    first_token = client.headers["Authorization"]
    first_cookie = client.cookies.get(COOKIE)
    other = await client.post("/api/auth/login", json={"identifier": "Alice", "password": "test-pass-1"})
    second_token = "Bearer " + other.json()["access_token"]
    second_cookie = client.cookies.get(COOKIE)
    assert (await client.post("/api/auth/logout-all")).status_code == 200
    assert COOKIE not in client.cookies
    for token in [first_token, second_token]:
        assert (await client.get("/api/auth/me", headers={"Authorization": token})).status_code == 401
    for cookie in [first_cookie, second_cookie]:
        assert (await client.post("/api/auth/refresh", headers={"Cookie": f"{COOKIE}={cookie}"})).status_code == 401
    assert (await client.post("/api/auth/login", json={"identifier": "Alice", "password": "test-pass-1"})).status_code == 200


async def test_dashboard_timing_scope_and_deleted_titles(client, store):
    url = "/api/dashboard/"
    assert (await client.get(url + "overview")).status_code == 401
    uid = await register(client)
    tid = store.create_task("private", "pending", user_id=uid)
    assert store.start_if_pending(tid)
    with store._connect() as conn:
        conn.execute("UPDATE research_task SET started_at = now() - interval '3 seconds' WHERE id=%s", (tid,))
    assert store.cancel_task(tid, 0)
    assert store.resume_task(tid, 0)
    assert not store.finish_if_running(tid)
    with store._connect() as conn:
        conn.execute("UPDATE research_task SET created_at = now() - interval '3 days' WHERE id=%s", (tid,))
    assert store.start_if_pending(tid, 1)
    assert store.finish_if_running(tid, run_id=1)
    for agent in ("researcher-1", "researcher-2"):
        store.add_trace(tid, agent, "llm", "", "", "", 8, 2, 0, 0.01, 9000)
    store.delete_history(tid, uid)
    store.create_task("failed", "failed", user_id=uid)
    queued = store.create_task("queued", "pending", user_id=uid)
    assert store.cancel_task(queued, 0)
    store.create_task("active", "running", user_id=uid)
    result = await client.get(url + "overview?period=7d")
    assert result.headers["cache-control"] == "private, no-store"
    data = result.json()
    assert data["summary"]["success"] == 0.5
    assert data["status"]["done"] == pytest.approx(1 / 3)
    assert 3000 <= data["summary"]["avg_ms"] < 8000
    assert not data["estimated"]
    assert data["summary"]["tokens"] == 20
    assert data["agents"] == [dict(agent="researcher", tokens=20, cost=0.02, ms=18000)]
    for suffix in ("?metric=duration", "?metric=tokens", "?metric=cost", "?status=done"):
        item = (await client.get(url + "ranking" + suffix)).json()["items"][0]
        assert item["question"] is None and item["task_id"] is None
    assert (await client.get(url + "overview?period=custom")).status_code == 422
    past = await client.get(url + "overview?period=custom&start=2000-01-01&end=2000-01-01")
    assert not past.json()["trends"]
    await register(client, "Bob")
    assert not (await client.get(url + "overview")).json()["trends"]
    assert not (await client.get(url + "ranking")).json()["items"]


async def test_research_options_history_and_comparison(client, store):
    uid = await register(client)
    base = {"question": "question", "research_mode": "deep"}
    for bad in ({"max_sub_questions": 9}, {"max_critic_rounds": -1}, {"language": "other"},
                {"researcher_steps": 999}, {"max_critic_rounds": False}):
        assert (await client.post("/api/research", json=dict(base, options=bad))).status_code == 422
    assert (await client.post("/api/research", json=dict(base, research_mode="simple"))).status_code == 422
    options = dict(max_sub_questions=2, max_critic_rounds=0, language="en")
    tid = (await client.post("/api/research", json=dict(base, options=options))).json()["task_id"]
    task = (await client.get(f"/api/tasks/{tid}")).json()
    assert task["resolved_mode"] == "deep"
    config = task["research_config"]
    assert config["max_sub_questions"] == 2 and config["max_critic_rounds"] == 0
    assert config["researcher_steps"] == 8 and config["language"] == "en"
    store.create_task("legacy", "done", user_id=uid)
    store.start_if_pending(tid)
    store.add_trace(tid, "writer", "llm", "", "", "", 10, 5, 15, 0.02, 50)
    store.finish_if_running(tid)
    history = (await client.get("/api/tasks?mode=deep&q=ques")).json()
    assert [r["id"] for r in history["items"]] == [tid]
    assert (await client.get("/api/tasks?mode=legacy")).json()["total"] == 1
    rows = (await client.get("/api/dashboard/overview")).json()["comparison"]
    deep = next(r for r in rows if r["strategy"] == "deep")
    assert deep["success"] == 1 and deep["avg_tokens"] == 15 and float(deep["avg_cost"]) == 0.02


async def test_evaluation_flow(client, store, monkeypatch):
    from app.evaluation import runner
    from app.evaluation.database import initialize, database, connect
    from app.api import evaluations
    from app.core.llm.base import LLMResponse
    from app.evaluation.metrics import grade

    dsn = initialize(store.dsn, store.dim)
    app.dependency_overrides[database] = lambda: dsn
    monkeypatch.setattr(runner, "database", lambda: dsn)
    monkeypatch.setattr(evaluations, "get_settings", app.dependency_overrides[get_settings])
    with connect(dsn) as c:
        assert c.info.dbname == "deepsearch_test"
        c.execute("TRUNCATE eval_run,eval_dataset CASCADE")
    class Model:
        model = "deepseek-chat"
        calls = 0
        valid = False

        async def chat(self, messages, tools):
            if "评审专家" in messages[0]["content"]:
                text = '{"relevance":5,"accuracy":4,"completeness":5,"structure":5,"summary":"ok"}' if self.valid else '{}'
            else:
                self.calls += 1
                text = '{"complexity":"simple","direct_answer":"yes"}'
            return LLMResponse(content=text, prompt_tokens=12, completion_tokens=3, total_tokens=15)
    model = Model()
    monkeypatch.setattr(runner, "models", lambda config, loader: (None, model, model))
    url = "/api/evaluations"
    assert (await client.get(url)).status_code == 401
    await register(client)
    assert len((await client.get(url)).json()["datasets"][0]["questions"]) == 10
    body = dict(name="demo", questions=[dict(question="Q?", expected="simple")])
    did = (await client.post(url + "/datasets", json=body)).json()["id"]
    path = url + "/datasets/" + str(did)
    assert (await client.put(path, json=body)).status_code == 409
    assert (await client.put(path, json=dict(body, version=1))).json()["version"] == 2
    payload = dict(dataset_id=did, version=2, name="trial", repeats=2, concurrency=2)
    rid = (await client.post(url + "/runs", json=payload)).json()["id"]
    run = url + "/runs/" + str(rid)
    assert (await client.post(run + "/cancel")).status_code == 200
    await runner.run_evaluation({}, rid, 0)
    assert model.calls == 0
    assert (await client.post(run + "/resume")).status_code == 200
    await runner.run_evaluation({}, rid, 2)
    failed = (await client.get(run)).json()
    assert failed["status"] == "partial", failed
    assert model.calls == 2
    model.valid = True
    assert (await client.post(run + "/retry")).status_code == 200
    await runner.run_evaluation({}, rid, 3)
    data = (await client.get(run)).json()
    assert data["status"] == "done", data
    assert len(data["items"]) == 2 and model.calls == 2
    item = data["items"][0]
    assert item["score"]["total"] == 93.75 and item["data"]["checks"]["matched"]
    assert item["data"]["judge_usage"]["tokens"] == 15
    assert "event: progress" in (await client.get(run + "/events")).text
    # 运行中取消后，原代次迟到的结果不能覆盖新一轮。
    another = (await client.post(url + "/runs", json=dict(payload, judge=False, repeats=1))).json()["id"]
    other_path = url + "/runs/" + str(another)
    config, rows = runner.claim(dsn, another, 0)
    task_id = runner.start_task(dsn, config, "Q?")
    store.add_trace(task_id, "planner", "llm", "", "", "", 2, 4, 6, 0.002, 1)
    assert runner.update(dsn, another, 0, rows[0]["id"], "running", {"task_id": task_id})
    assert (await client.post(other_path + "/cancel")).status_code == 200
    assert store.run_status(task_id, 0) == "cancelled"
    assert (await client.post(other_path + "/resume")).status_code == 200
    assert not runner.update(dsn, another, 0, rows[0]["id"], "done", {})
    await runner.run_evaluation({}, another, 2)
    result = (await client.get(other_path)).json()["items"][0]
    assert result["previous"][0]["data"]["stats"]["total_tokens"] == 6
    assert result["status"] == "done" and result["score"] is None
    assert (await client.delete(path)).status_code == 200
    assert (await client.get(run)).json()["config"]["dataset"] == "demo"
    with pytest.raises(ValueError):
        grade('{"summary":"ok","accuracy":99}', False, False)
    await register(client, "Bob")
    assert (await client.get(run)).status_code == 404
    assert (await client.post(run + "/retry")).status_code == 404
    assert (await client.get(url)).json()["runs"] == []
