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
