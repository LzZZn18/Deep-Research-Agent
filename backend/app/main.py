from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError

from app.api import auth, dashboard, evaluations, tasks, users
from app.core.config import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 在 API 接受请求之前检查配置，避免缺失密钥时仍然报告健康。
    get_settings().signing_key()
    yield


app = FastAPI(title="Deep Research", version="0.2.0", lifespan=lifespan)

# Vite 和 Nginx 均通过同源 /api 代理，不开放跨域 Cookie 请求。
app.include_router(auth.router, prefix="/api")
app.include_router(tasks.router, prefix="/api")
app.include_router(users.router, prefix="/api")
app.include_router(evaluations.router, prefix="/api")
app.include_router(dashboard.router, prefix="/api")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if not request.url.path.startswith("/api/auth/"):
        return await request_validation_exception_handler(request, exc)
    # 不回显 Pydantic 错误中的原始输入，尤其是密码。
    messages = {
        "username": "用户名需为 2 至 50 个字母、汉字、数字、下划线或短横线",
        "email": "请输入有效的邮箱地址",
        "password": "请检查密码长度，注册密码需为 8 至 128 个字符",
        "new_password": "新密码需为 8 至 128 个字符",
    }
    field = exc.errors()[0]["loc"][-1]
    return JSONResponse({"detail": messages.get(field, "请检查输入内容")}, status_code=422)


@app.exception_handler(RedisError)
async def redis_error(request: Request, exc: RedisError):
    return JSONResponse({"detail": "会话或队列服务暂时不可用，请稍后重试"}, status_code=503)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}
