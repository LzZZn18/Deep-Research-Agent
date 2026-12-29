from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from psycopg.errors import UniqueViolation

from app.core.auth import COOKIE, hasher, matches, unauthorized
from app.core.dependencies import Auth, CurrentUser
from app.schemas.user import Account, Login, PasswordChange, Register, SessionResponse, UserProfile


def require_app_header(request: Request, x_requested_with: str | None = Header(default=None)):
    # 前端走同源 /api 代理。拒绝不带自定义头的跨站表单写入。
    if request.method != "GET" and x_requested_with != "DeepResearch":
        raise HTTPException(403, "请通过应用提交请求")


router = APIRouter(prefix="/auth", tags=["账户"], dependencies=[Depends(require_app_header)])


def client_address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", status_code=201)
def register(data: Register, request: Request, response: Response, auth: Auth) -> SessionResponse:
    auth.limit("register", client_address(request), 10)
    try:
        user = auth.users.create(data.username, data.email, hasher.hash(data.password))
    except UniqueViolation:
        raise HTTPException(409, "用户名或邮箱已被使用") from None
    return auth.issue(user, response)


@router.post("/login")
def login(data: Login, request: Request, response: Response, auth: Auth) -> SessionResponse:
    auth.limit("login-ip", client_address(request), 60)
    auth.limit("login-account", data.identifier, 10)
    user = auth.users.find_login(data.identifier)
    if not matches(user, data.password):
        raise HTTPException(401, "用户名、邮箱或密码不正确")
    user = auth.users.record_login(user["id"], user["auth_version"])
    if not user:
        raise unauthorized()
    return auth.issue(user, response)


@router.post("/refresh")
def refresh(request: Request, response: Response, auth: Auth) -> SessionResponse:
    return auth.refresh(request.cookies.get(COOKIE), response)


@router.post("/logout")
def logout(request: Request, response: Response, auth: Auth):
    auth.logout(request.cookies.get(COOKIE), response)
    return {"ok": True}


@router.post("/logout-all")
def logout_all(principal: CurrentUser, response: Response, auth: Auth):
    if not auth.users.revoke_sessions(principal.id, principal.user["auth_version"]):
        raise unauthorized()
    auth.logout(None, response)
    return {"ok": True}


@router.get("/me", response_model=UserProfile)
def me(principal: CurrentUser):
    return principal.user


@router.put("/profile", response_model=UserProfile)
def profile(data: Account, principal: CurrentUser, auth: Auth):
    try:
        updated = auth.users.update(principal.id, principal.user["auth_version"], data.username, data.email)
    except UniqueViolation:
        raise HTTPException(409, "用户名或邮箱已被使用") from None
    if not updated:
        raise unauthorized()
    return updated


@router.put("/password")
def change_password(data: PasswordChange, principal: CurrentUser, auth: Auth, response: Response):
    auth.limit("password", str(principal.id), 8)
    if not matches(principal.user, data.current_password):
        raise HTTPException(400, "当前密码不正确")
    if data.current_password == data.new_password:
        raise HTTPException(400, "新密码不能与当前密码相同")
    if not auth.users.change_password(principal.id, principal.user["auth_version"], hasher.hash(data.new_password)):
        raise unauthorized()
    # 数据库版本已使所有旧会话失效，Redis 键会随 TTL 自动清理。
    auth.logout(None, response)
    return {"ok": True}
