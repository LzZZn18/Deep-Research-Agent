from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.dependencies import Auth, CurrentUser
from app.repositories.dashboard import query

router = APIRouter(prefix="/dashboard", tags=["数据分析"])


def date_range(response: Response, period: Literal["all", "7d", "30d", "custom"] = "all",
               start: date | None = None, end: date | None = None):
    response.headers["Cache-Control"] = "private, no-store"
    today = datetime.now(timezone(timedelta(hours=8))).date()
    if period == "custom":
        if not start or not end or not start <= end <= today:
            raise HTTPException(422, "请选择有效的日期范围，结束日期不能晚于今天")
    else:
        end = today
        start = date.min if period == "all" else today - timedelta(days=int(period[:-1]) - 1)
    return start, end + timedelta(days=1)


@router.get("/overview")
def overview(principal: CurrentUser, auth: Auth, dates: tuple = Depends(date_range)):
    return query(auth.users.dsn, principal.id, *dates)


@router.get("/ranking")
def ranking(principal: CurrentUser, auth: Auth, dates: tuple = Depends(date_range),
            metric: Literal["tokens", "cost", "duration"] = "tokens",
            status: Literal["done", "failed", "cancelled"] | None = None,
            page: int = Query(1, ge=1, le=1_000_000)):
    return query(auth.users.dsn, principal.id, *dates, metric=metric, status=status, page=page)
