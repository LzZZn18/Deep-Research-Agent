from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis import Redis

from app.core.auth import AuthService, Principal, unauthorized
from app.core.config import get_settings
from app.rag.store import VectorStore
from app.repositories.user import UserRepository


@lru_cache
def get_store() -> VectorStore:
    settings = get_settings()
    store = VectorStore(settings.db_url, settings.embedding_dim)
    store.init_schema()
    return store


@lru_cache
def get_auth() -> AuthService:
    settings = get_settings()
    users = UserRepository(get_store().dsn)
    redis = Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=3, socket_connect_timeout=3)
    return AuthService(settings, users, redis)


Auth = Annotated[AuthService, Depends(get_auth)]
bearer = HTTPBearer(auto_error=False)


def current_user(auth: Auth, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Principal:
    if not credentials:
        raise unauthorized()
    return auth.authenticate(credentials.credentials)


CurrentUser = Annotated[Principal, Depends(current_user)]
