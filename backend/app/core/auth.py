"""JWT 仅保存身份和会话编号，Redis 保存当前有效的刷新令牌编号。"""

import hashlib
import secrets
import time
from dataclasses import dataclass
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from argon2.low_level import Type
from fastapi import HTTPException, Response
from redis import Redis

from app.core.config import Settings
from app.repositories.user import UserRepository
from app.schemas.user import SessionResponse, UserProfile

hasher = PasswordHasher(type=Type.ID)
COOKIE = "dr_refresh"
COOKIE_PATH = "/api/auth"

_ROTATE = """
if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end
redis.call('set', KEYS[1], ARGV[2], 'EX', ARGV[3])
return 1
"""
_LIMIT = """
local count = redis.call('incr', KEYS[1])
if count == 1 then redis.call('expire', KEYS[1], ARGV[1]) end
return count
"""


@lru_cache
def _dummy_hash() -> str:
    return hasher.hash(secrets.token_urlsafe(32))


def matches(user: dict | None, password: str) -> bool:
    try:
        hasher.verify(user["password_hash"] if user else _dummy_hash(), password)
    except VerifyMismatchError:
        return False
    return bool(user and user["is_active"])


def unauthorized():
    return HTTPException(401, "登录已过期，请重新登录", headers={"WWW-Authenticate": "Bearer"})


@dataclass
class Principal:
    user: dict
    sid: str
    expires: int

    @property
    def id(self):
        return self.user["id"]


class AuthService:
    def __init__(self, settings: Settings, users: UserRepository, redis: Redis, prefix="deepresearch:auth:"):
        self.settings = settings
        self.users = users
        self.redis = redis
        self.prefix = prefix
        self.key = settings.signing_key()

    def limit(self, category: str, identifier: str, count: int, seconds: int = 60):
        digest = hashlib.sha256(identifier.lower().encode()).hexdigest()
        key = f"{self.prefix}limit:{category}:{digest}"
        if self.redis.eval(_LIMIT, 1, key, seconds) > count:
            raise HTTPException(429, "操作过于频繁，请稍后重试", headers={"Retry-After": str(seconds)})

    def _session(self, sid):
        return self.prefix + "session:" + sid

    def _decode(self, token: str | None, kind: str):
        try:
            claims = jwt.decode(token or "", self.key, algorithms=["HS256"], options={
                "require": ["sub", "sid", "ver", "kind", "iat", "exp", "jti"],
            })
        except jwt.InvalidTokenError:
            raise unauthorized() from None
        if claims["kind"] != kind:
            raise unauthorized()
        return claims

    def authenticate(self, token: str) -> Principal:
        claims = self._decode(token, "access")
        if not self.redis.exists(self._session(claims["sid"])):
            raise unauthorized()
        user = self.users.active(int(claims["sub"]), claims["ver"])
        if not user:
            raise unauthorized()
        return Principal(user, claims["sid"], claims["exp"])

    def still_active(self, principal: Principal) -> bool:
        return bool(principal.expires > time.time()
                    and self.redis.exists(self._session(principal.sid))
                    and self.users.active(principal.id, principal.user["auth_version"]))

    def issue(self, user: dict, response: Response, previous: dict | None = None) -> SessionResponse:
        sid = previous["sid"] if previous else secrets.token_urlsafe(32)
        now = int(time.time())
        base = {"sub": str(user["id"]), "sid": sid, "ver": user["auth_version"], "iat": now}
        lifetime = self.settings.refresh_days * 86400
        jti = secrets.token_urlsafe(32)
        refresh = jwt.encode({**base, "kind": "refresh", "jti": jti, "exp": now + lifetime},
                             self.key, algorithm="HS256")
        access = jwt.encode({**base, "kind": "access", "jti": secrets.token_urlsafe(16),
                             "exp": now + self.settings.access_minutes * 60}, self.key, algorithm="HS256")
        if previous:
            # 多个并发刷新只允许一个替换旧编号，退出后也不会重建会话。
            if not self.redis.eval(_ROTATE, 1, self._session(sid), previous["jti"], jti, lifetime):
                raise unauthorized()
        else:
            self.redis.set(self._session(sid), jti, ex=lifetime)
        response.set_cookie(COOKIE, refresh, max_age=lifetime, path=COOKIE_PATH,
                            httponly=True, secure=self.settings.cookie_secure, samesite="strict")
        response.headers["Cache-Control"] = "no-store"
        return SessionResponse(access_token=access, user=UserProfile.model_validate(user))

    def refresh(self, token: str | None, response: Response) -> SessionResponse:
        claims = self._decode(token, "refresh")
        user = self.users.active(int(claims["sub"]), claims["ver"])
        if not user:
            raise unauthorized()
        return self.issue(user, response, claims)

    def logout(self, token: str | None, response: Response):
        if token:
            try:
                claims = self._decode(token, "refresh")
            except HTTPException:
                pass
            else:
                self.redis.delete(self._session(claims["sid"]))
        response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True,
                               secure=self.settings.cookie_secure, samesite="strict")
