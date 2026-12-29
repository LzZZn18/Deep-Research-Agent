import psycopg
from psycopg.rows import dict_row


class UserRepository:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def _one(self, sql, *params):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            return conn.execute(sql, params).fetchone()

    def create(self, username: str, email: str, password_hash: str) -> dict:
        return self._one(
            "INSERT INTO users (username, email, password_hash, last_login_at) "
            "VALUES (%s, %s, %s, now()) RETURNING *", username, email, password_hash,
        )

    def find_login(self, identifier: str) -> dict | None:
        return self._one(
            "SELECT * FROM users WHERE lower(username) = lower(%s) OR lower(email) = lower(%s)",
            identifier, identifier,
        )

    def record_login(self, user_id: int, version: int) -> dict | None:
        return self._one(
            "UPDATE users SET last_login_at = now() WHERE id = %s AND auth_version = %s "
            "AND is_active RETURNING *", user_id, version,
        )

    def active(self, user_id: int, version: int) -> dict | None:
        return self._one(
            "SELECT * FROM users WHERE id = %s AND auth_version = %s AND is_active",
            user_id, version,
        )

    def update(self, user_id: int, version: int, username: str, email: str) -> dict | None:
        return self._one(
            "UPDATE users SET username = %s, email = %s, updated_at = now() "
            "WHERE id = %s AND auth_version = %s AND is_active RETURNING *",
            username, email, user_id, version,
        )

    def change_password(self, user_id: int, version: int, password_hash: str) -> bool:
        return self._one(
            "UPDATE users SET password_hash = %s, auth_version = auth_version + 1, updated_at = now() "
            "WHERE id = %s AND auth_version = %s AND is_active RETURNING id",
            password_hash, user_id, version,
        ) is not None

    def revoke_sessions(self, user_id: int, version: int) -> bool:
        return self._one(
            "UPDATE users SET auth_version = auth_version + 1, updated_at = now() "
            "WHERE id = %s AND auth_version = %s AND is_active RETURNING id",
            user_id, version,
        ) is not None

    def usage(self, user_id: int, period: str, page: int, page_size: int) -> dict:
        """按模型调用时间归集。已删除的研究仍产生费用，但不返回原问题和链接。"""
        where = "t.user_id = %s AND tr.kind = 'llm' AND tr.created_at <= now()"
        params = [user_id]
        if period != "all":
            where += " AND tr.created_at >= date_trunc(%s, now(), 'Asia/Shanghai')"
            params.append({"today": "day", "month": "month"}[period])
        metrics = """
            SUM(tr.prompt_tokens) AS prompt_tokens,
            SUM(tr.completion_tokens) AS completion_tokens,
            SUM(COALESCE(NULLIF(tr.total_tokens, 0), tr.prompt_tokens + tr.completion_tokens)) AS total_tokens,
            SUM(tr.cost::numeric) AS cost
        """
        source = f"FROM task_trace tr JOIN research_task t ON t.id = tr.task_id WHERE {where}"
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            agents = conn.execute(
                f"SELECT tr.agent, {metrics} {source} GROUP BY tr.agent ORDER BY total_tokens DESC, tr.agent",
                params,
            ).fetchall()
            details = conn.execute(
                f"""
                SELECT CASE WHEN t.deleted_at IS NULL THEN t.id END AS task_id,
                       CASE WHEN t.deleted_at IS NULL THEN t.question END AS question,
                       MAX(tr.created_at) AS last_used_at, {metrics}
                {source}
                GROUP BY t.id
                ORDER BY last_used_at DESC, t.id DESC
                LIMIT %s OFFSET %s
                """,
                [*params, page_size + 1, (page - 1) * page_size],
            ).fetchall()
        summary = {
            key: sum(row[key] for row in agents)
            for key in ("prompt_tokens", "completion_tokens", "total_tokens", "cost")
        }
        return {
            "summary": summary, "agents": agents, "items": details[:page_size],
            "page": page, "has_more": len(details) > page_size,
        }
