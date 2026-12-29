from typing import Literal

from fastapi import APIRouter, Query, Response

from app.core.dependencies import Auth, CurrentUser

router = APIRouter(prefix="/users", tags=["个人中心"])


@router.get("/usage")
def usage(
    principal: CurrentUser,
    auth: Auth,
    response: Response,
    period: Literal["all", "month", "today"] = "all",
    page: int = Query(1, ge=1, le=1_000_000),
    page_size: int = Query(8, ge=1, le=50),
):
    response.headers["Cache-Control"] = "private, no-store"
    return auth.users.usage(principal.id, period, page, page_size)
