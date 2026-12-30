import json
import re
import urllib.parse

import psycopg

# ---- 长期库（方案 C 第二阶段）评分与晋升参数 ----
REUSE_WEIGHT = 2              # 复用次数权重
AUTHORITATIVE_BONUS = 2       # 权威域名加分
EXPIRY_PENALTY = 3            # 易过期内容扣分
PROMOTION_REUSE_MIN = 2       # 至少被 N 个任务复用才可能晋升
PROMOTION_SCORE_THRESHOLD = 2  # 晋升分阈值
EVERGREEN_TTL_DAYS = 90       # 常规来源晋升后存活天数
TIME_SENSITIVE_TTL_DAYS = 7   # 易过期来源晋升后存活天数
LIBRARY_MIN_SIMILARITY = 0.3  # 长期库回退检索最低相似度

AUTHORITATIVE_DOMAINS = (
    "wikipedia.org", "nature.com", "science.org", "arxiv.org", "who.int",
    "gov.cn", "gov", "edu.cn", "edu",
)
TIME_SENSITIVE_HINTS = (
    "新闻", "最新", "今日", "昨日", "本周", "股价", "股票", "价格", "行情",
    "汇率", "天气", "预测", "公告", "快讯",
)

_YEAR_RE = re.compile(r"(19|20)\d{2}")


def _domain_score(url: str) -> int:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    for d in AUTHORITATIVE_DOMAINS:
        if host == d or host.endswith("." + d):
            return AUTHORITATIVE_BONUS
    return 0


def _is_time_sensitive(url: str, title: str) -> bool:
    text = f"{url} {title or ''}"
    if _YEAR_RE.search(text):
        return True
    return any(h in text for h in TIME_SENSITIVE_HINTS)


class VectorStore:
    """基于 PostgreSQL + pgvector 的向量存储（方案 C：任务隔离 + 长期库）。

    - research_task：顶层任务
    - source：来源（url 在用户内唯一，只存一份）
    - chunk：来源切出的片段 + 向量（归 source，不重复）
    - task_source：任务↔来源关联，citation_no 为任务内从 1 起的引用编号
    - source_pool：长期库，来源复用达阈值后晋升，带评分与到期淘汰
    """

    def __init__(self, dsn: str, dim: int):
        self.dsn = dsn
        self.dim = dim

    def _connect(self):
        return psycopg.connect(self.dsn)

    def init_schema(self) -> None:
        with self._connect() as conn:
            # API 和 worker 可能同时启动，串行执行兼容迁移。
            conn.execute("SELECT pg_advisory_xact_lock(73192215)")
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS users (
                    id BIGSERIAL PRIMARY KEY,
                    username VARCHAR(50) NOT NULL,
                    email VARCHAR(255) NOT NULL,
                    password_hash TEXT NOT NULL,
                    avatar_url TEXT,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    auth_version INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    last_login_at TIMESTAMPTZ
                );
                CREATE UNIQUE INDEX IF NOT EXISTS users_name_key ON users (lower(username));
                CREATE UNIQUE INDEX IF NOT EXISTS users_email_key ON users (lower(email));
                CREATE TABLE IF NOT EXISTS research_task (
                    id SERIAL PRIMARY KEY,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'running',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE TABLE IF NOT EXISTS source (
                    id SERIAL PRIMARY KEY,
                    url TEXT NOT NULL,
                    title TEXT
                );
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id);
                CREATE INDEX IF NOT EXISTS task_owner_time ON research_task (user_id, created_at DESC);
                ALTER TABLE source ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id);
                ALTER TABLE source DROP CONSTRAINT IF EXISTS source_url_key;
                CREATE UNIQUE INDEX IF NOT EXISTS source_owner_url ON source (user_id, url) NULLS NOT DISTINCT;
                CREATE TABLE IF NOT EXISTS chunk (
                    id SERIAL PRIMARY KEY,
                    source_id INTEGER NOT NULL REFERENCES source(id) ON DELETE CASCADE,
                    chunk TEXT NOT NULL,
                    embedding vector({self.dim})
                );
                CREATE TABLE IF NOT EXISTS task_source (
                    task_id INTEGER NOT NULL REFERENCES research_task(id) ON DELETE CASCADE,
                    source_id INTEGER NOT NULL REFERENCES source(id) ON DELETE CASCADE,
                    citation_no INTEGER NOT NULL,
                    PRIMARY KEY (task_id, source_id)
                );
                CREATE TABLE IF NOT EXISTS source_pool (
                    source_id INTEGER PRIMARY KEY REFERENCES source(id) ON DELETE CASCADE,
                    is_long_term BOOLEAN NOT NULL DEFAULT false,
                    quality_score INTEGER NOT NULL DEFAULT 0,
                    reuse_count INTEGER NOT NULL DEFAULT 0,
                    last_referenced_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    promoted_at TIMESTAMPTZ,
                    expires_at TIMESTAMPTZ
                );
                CREATE INDEX IF NOT EXISTS chunk_embedding_idx
                    ON chunk USING hnsw (embedding vector_cosine_ops);
                CREATE INDEX IF NOT EXISTS source_pool_long_term_idx
                    ON source_pool (is_long_term) WHERE is_long_term;
                CREATE TABLE IF NOT EXISTS task_trace (
                    id SERIAL PRIMARY KEY,
                    task_id INTEGER NOT NULL REFERENCES research_task(id) ON DELETE CASCADE,
                    agent TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    name TEXT,
                    input_preview TEXT,
                    output_preview TEXT,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost REAL NOT NULL DEFAULT 0,
                    duration_ms INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                CREATE INDEX IF NOT EXISTS task_trace_task_idx ON task_trace (task_id);
                CREATE TABLE IF NOT EXISTS task_checkpoint (
                    task_id INTEGER PRIMARY KEY REFERENCES research_task(id) ON DELETE CASCADE,
                    stage TEXT NOT NULL DEFAULT 'created',
                    plan TEXT,
                    findings TEXT,
                    draft TEXT,
                    critic_round INTEGER NOT NULL DEFAULT 0,
                    critic_rounds TEXT,
                    used_tokens INTEGER NOT NULL DEFAULT 0,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                );
                """
            )
            # 历史记录：保存最终报告（已存在的库用 IF NOT EXISTS 平滑加列）
            conn.execute("ALTER TABLE research_task ADD COLUMN IF NOT EXISTS report TEXT")
            conn.execute("ALTER TABLE research_task ADD COLUMN IF NOT EXISTS run_id INTEGER NOT NULL DEFAULT 0")
            conn.execute("""
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS research_mode VARCHAR NOT NULL DEFAULT 'legacy';
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS resolved_mode VARCHAR;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS research_config JSONB;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS finished_at TIMESTAMPTZ;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS duration_ms BIGINT;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS duration_estimated BOOLEAN NOT NULL DEFAULT false;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS is_favorite BOOLEAN NOT NULL DEFAULT false;
                ALTER TABLE research_task ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
                CREATE INDEX IF NOT EXISTS task_favorites_by_owner
                    ON research_task (user_id, created_at DESC, id DESC)
                    WHERE is_favorite AND deleted_at IS NULL;
            """)
            conn.execute("ALTER TABLE task_checkpoint ADD COLUMN IF NOT EXISTS critic_rounds TEXT")
            conn.commit()

    def create_task(self, question: str, status: str = "running", *, user_id: int | None = None,
                    research_mode: str = "legacy", research_config: dict | None = None) -> int:
        """创建研究任务，返回 task_id（可指定初始状态，如入队前 pending）。"""
        with self._connect() as conn:
            row = conn.execute(
                """INSERT INTO research_task (question, status, user_id, research_mode, resolved_mode, research_config)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb) RETURNING id""",
                (question, status, user_id, research_mode,
                 None if research_mode in ("legacy", "auto") else research_mode,
                 json.dumps(research_config) if research_config else None),
            ).fetchone()
            conn.commit()
        return row[0]

    def find_done_task(self, question: str, user_id: int) -> dict | None:
        """查找最近一条相同问题且已完成的任务（用于提示式复用）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, question, status, created_at, research_mode, research_config FROM research_task "
                "WHERE question = %s AND user_id = %s AND status = 'done' AND deleted_at IS NULL "
                "ORDER BY created_at DESC, id DESC LIMIT 1",
                (question, user_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "id": row[0],
            "question": row[1],
            "status": row[2],
            "created_at": row[3].isoformat(),
            "research_mode": row[4], "options": (row[5] or {}).get("options", {}),
        }

    def _assign_citation(self, conn, task_id: int, source_id: int) -> int:
        """把来源关联到任务并分配任务内引用号（已存在则复用）。

        先对任务行加 FOR UPDATE 锁，保证并发 Researcher 下引用编号不重号。
        """
        owner = conn.execute(
            "SELECT t.id FROM research_task t JOIN source s ON s.id = %s "
            "WHERE t.id = %s AND s.user_id IS NOT DISTINCT FROM t.user_id FOR UPDATE OF t",
            (source_id, task_id),
        ).fetchone()
        if not owner:
            raise ValueError("来源与任务归属不一致")
        conn.execute(
            """
            INSERT INTO task_source (task_id, source_id, citation_no)
            SELECT %s, %s, COALESCE(MAX(citation_no), 0) + 1
            FROM task_source WHERE task_id = %s
            ON CONFLICT (task_id, source_id) DO NOTHING
            """,
            (task_id, source_id, task_id),
        )
        return conn.execute(
            "SELECT citation_no FROM task_source WHERE task_id = %s AND source_id = %s",
            (task_id, source_id),
        ).fetchone()[0]

    def _refresh_pool(self, conn, source_id: int) -> None:
        """重算该来源的复用次数与晋升分，并按阈值晋升/续期。"""
        row = conn.execute(
            "SELECT url, title FROM source WHERE id = %s", (source_id,)
        ).fetchone()
        if row is None:
            return
        url, title = row
        reuse = conn.execute(
            "SELECT COUNT(*) FROM task_source WHERE source_id = %s", (source_id,)
        ).fetchone()[0]

        time_sensitive = _is_time_sensitive(url, title)
        score = reuse * REUSE_WEIGHT + _domain_score(url) - (
            EXPIRY_PENALTY if time_sensitive else 0
        )
        is_long_term = reuse >= PROMOTION_REUSE_MIN and score >= PROMOTION_SCORE_THRESHOLD
        ttl_days = TIME_SENSITIVE_TTL_DAYS if time_sensitive else EVERGREEN_TTL_DAYS

        conn.execute(
            """
            INSERT INTO source_pool (source_id, is_long_term, quality_score, reuse_count, last_referenced_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (source_id) DO UPDATE SET
                is_long_term = EXCLUDED.is_long_term,
                quality_score = EXCLUDED.quality_score,
                reuse_count = EXCLUDED.reuse_count,
                last_referenced_at = now()
            """,
            (source_id, is_long_term, score, reuse),
        )
        if is_long_term:
            conn.execute(
                "UPDATE source_pool SET promoted_at = now() WHERE source_id = %s AND promoted_at IS NULL",
                (source_id,),
            )
            conn.execute(
                "UPDATE source_pool SET expires_at = now() + (%s * interval '1 day') WHERE source_id = %s",
                (ttl_days, source_id),
            )
        else:
            conn.execute(
                "UPDATE source_pool SET expires_at = NULL WHERE source_id = %s",
                (source_id,),
            )

    def add_source(
        self,
        task_id: int,
        url: str,
        title: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ) -> int:
        """抓取后入库一个来源：来源按用户去重、chunk 幂等重写、关联到任务。返回任务内引用号。"""
        with self._connect() as conn:
            source_id = conn.execute(
                "INSERT INTO source (url, title, user_id) SELECT %s, %s, user_id FROM research_task WHERE id = %s "
                "ON CONFLICT (user_id, url) DO UPDATE SET title = EXCLUDED.title RETURNING id",
                (url, title, task_id),
            ).fetchone()[0]

            conn.execute("DELETE FROM chunk WHERE source_id = %s", (source_id,))
            for chunk, emb in zip(chunks, embeddings):
                conn.execute(
                    "INSERT INTO chunk (source_id, chunk, embedding) VALUES (%s, %s, %s::vector)",
                    (source_id, chunk, _vec_str(emb)),
                )

            citation_no = self._assign_citation(conn, task_id, source_id)
            self._refresh_pool(conn, source_id)
            conn.commit()
        return citation_no

    def get_source(self, url: str, task_id: int) -> dict | None:
        """按 url 查来源（抓取缓存用）。返回 {'id', 'title'} 或 None。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT s.id, s.title FROM source s JOIN research_task t "
                "ON s.user_id IS NOT DISTINCT FROM t.user_id WHERE s.url = %s AND t.id = %s",
                (url, task_id),
            ).fetchone()
        return {"id": row[0], "title": row[1]} if row else None

    def link_source(self, task_id: int, source_id: int) -> int:
        """把已存在的来源关联到当前任务（复用已有 chunk，不重新抓取）。返回任务内引用号。"""
        with self._connect() as conn:
            citation_no = self._assign_citation(conn, task_id, source_id)
            self._refresh_pool(conn, source_id)
            conn.commit()
        return citation_no

    def search(
        self, task_id: int, query_embedding: list[float], top_k: int = 5
    ) -> list[dict]:
        """只在本任务抓取的来源范围内做余弦检索，返回引用编号、来源与相似度。"""
        vec = _vec_str(query_embedding)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ts.citation_no, s.url, s.title, c.chunk,
                       1 - (c.embedding <=> %s::vector) AS similarity
                FROM chunk c
                JOIN source s ON s.id = c.source_id
                JOIN task_source ts ON ts.source_id = c.source_id
                WHERE ts.task_id = %s
                ORDER BY c.embedding <=> %s::vector
                LIMIT %s
                """,
                (vec, task_id, vec, top_k),
            ).fetchall()
        return [
            {"citation_id": r[0], "url": r[1], "title": r[2], "chunk": r[3], "similarity": r[4]}
            for r in rows
        ]

    def search_library(
        self, task_id: int, query_embedding: list[float], top_k: int = 5
    ) -> list[dict]:
        """在长期库中检索（排除本任务已有来源），命中后自动关联引用号并计入复用。"""
        vec = _vec_str(query_embedding)
        with self._connect() as conn:
            # 先淘汰到期来源
            conn.execute(
                "UPDATE source_pool SET is_long_term = false, expires_at = NULL "
                "WHERE is_long_term AND expires_at IS NOT NULL AND expires_at < now()"
            )
            rows = conn.execute(
                """
                SELECT c.source_id, s.url, s.title, c.chunk,
                       1 - (c.embedding <=> %s::vector) AS similarity
                FROM chunk c
                JOIN source s ON s.id = c.source_id
                JOIN source_pool p ON p.source_id = c.source_id
                JOIN research_task t ON t.id = %s AND s.user_id IS NOT DISTINCT FROM t.user_id
                WHERE p.is_long_term
                  AND (p.expires_at IS NULL OR p.expires_at > now())
                  AND c.source_id NOT IN (SELECT source_id FROM task_source WHERE task_id = %s)
                  AND 1 - (c.embedding <=> %s::vector) >= %s
                ORDER BY c.embedding <=> %s::vector
                LIMIT %s
                """,
                (vec, task_id, task_id, vec, LIBRARY_MIN_SIMILARITY, vec, top_k),
            ).fetchall()

            results = []
            seen: set[int] = set()
            for r in rows:
                source_id, url, title, chunk, sim = r
                if source_id in seen:
                    continue
                seen.add(source_id)
                citation_no = self._assign_citation(conn, task_id, source_id)
                self._refresh_pool(conn, source_id)
                results.append({
                    "citation_id": citation_no,
                    "url": url,
                    "title": title,
                    "chunk": chunk,
                    "similarity": sim,
                })
            conn.commit()
            return results

    def list_task_sources(self, task_id: int) -> list[dict]:
        """列出任务所有来源的引用表（[n] → 标题/链接），供撰写/审核使用。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT ts.citation_no, s.title, s.url
                FROM task_source ts
                JOIN source s ON s.id = ts.source_id
                WHERE ts.task_id = %s
                ORDER BY ts.citation_no
                """,
                (task_id,),
            ).fetchall()
        return [{"citation_id": r[0], "title": r[1], "url": r[2]} for r in rows]

    def set_task_status(self, task_id: int, status: str) -> None:
        """更新任务状态（续跑时把 failed/cancelled 重置为 running）。"""
        with self._connect() as conn:
            conn.execute(
                "UPDATE research_task SET status = %s, updated_at = now() WHERE id = %s",
                (status, task_id),
            )
            conn.commit()

    def finish_task(self, task_id: int, status: str = "done") -> None:
        self.set_task_status(task_id, status)

    def run_status(self, task_id: int, run_id: int) -> str | None:
        """旧轮次被续跑取代时返回 None。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM research_task WHERE id = %s AND run_id = %s",
                (task_id, run_id),
            ).fetchone()
        return row[0] if row else None

    # 与状态变更原子提交本轮耗时。排队时取消不增加耗时。
    _stop_clock = """
        finished_at = now(), updated_at = now(),
        duration_estimated = duration_estimated OR (status = 'running' AND started_at IS NULL),
        duration_ms = COALESCE(duration_ms, 0) + CASE WHEN status = 'running'
            THEN GREATEST(0, EXTRACT(EPOCH FROM now() - COALESCE(started_at, created_at)) * 1000)::bigint
            ELSE 0 END
    """

    def cancel_task(self, task_id: int, run_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute(
                f"UPDATE research_task SET status = 'cancelled', {self._stop_clock} "
                "WHERE id = %s AND run_id = %s AND status IN ('pending', 'running')",
                (task_id, run_id),
            ).rowcount == 1

    def resume_task(self, task_id: int, run_id: int) -> bool:
        with self._connect() as conn:
            return conn.execute(
                """UPDATE research_task SET status = 'pending', run_id = run_id + 1, updated_at = now(),
                    started_at = NULL, finished_at = NULL,
                    duration_estimated = duration_estimated OR duration_ms IS NULL,
                    duration_ms = COALESCE(duration_ms,
                        GREATEST(0, EXTRACT(EPOCH FROM updated_at - created_at) * 1000)::bigint)
                """
                "WHERE id = %s AND run_id = %s AND deleted_at IS NULL AND status IN ('cancelled', 'failed')",
                (task_id, run_id),
            ).rowcount == 1

    def fail_pending(self, task_id: int, run_id: int) -> None:
        with self._connect() as conn:
            conn.execute(
                f"UPDATE research_task SET status = 'failed', {self._stop_clock} "
                "WHERE id = %s AND run_id = %s AND status = 'pending'", (task_id, run_id),
            )

    def finish_if_running(self, task_id: int, status: str = "done", *,
                          run_id: int = 0, report: str | None = None) -> bool:
        """报告和终态一起提交，取消或续跑后旧 worker 无权写回。"""
        with self._connect() as conn:
            return conn.execute(
                f"UPDATE research_task SET status = %s, report = COALESCE(%s, report), {self._stop_clock} "
                "WHERE id = %s AND run_id = %s AND status = 'running'",
                (status, report, task_id, run_id),
            ).rowcount == 1

    def start_if_pending(self, task_id: int, run_id: int = 0) -> bool:
        """仅当任务仍为 pending 时才置为 running；已被取消则返回 False。"""
        with self._connect() as conn:
            row = conn.execute(
                "UPDATE research_task SET status = 'running', started_at = now(), updated_at = now() "
                "WHERE id = %s AND run_id = %s AND status = 'pending' RETURNING id",
                (task_id, run_id),
            ).fetchone()
            conn.commit()
        return row is not None

    def task_strategy(self, task_id: int, run_id: int):
        with self._connect() as conn:
            return conn.execute(
                "SELECT research_mode, resolved_mode, research_config FROM research_task "
                "WHERE id = %s AND run_id = %s AND status = 'running'", (task_id, run_id),
            ).fetchone()

    def save_checkpoint(
        self,
        task_id: int,
        stage: str,
        plan: dict | None = None,
        findings: list | None = None,
        draft: str | None = None,
        critic_round: int = 0,
        critic_rounds: list | None = None,
        used_tokens: int = 0,
        run_id: int = 0,
        strategy: tuple[str, dict] | None = None,
    ) -> None:
        """保存/更新任务断点检查点（plan/findings 存 JSON 字符串）。"""
        with self._connect() as conn:
            # to_thread 已开始的事务可能晚于协程取消，锁定所属轮次后再写。
            if not conn.execute(
                "SELECT 1 FROM research_task WHERE id = %s AND run_id = %s AND status = 'running' FOR UPDATE",
                (task_id, run_id),
            ).fetchone():
                return
            if strategy:
                conn.execute(
                    "UPDATE research_task SET resolved_mode = %s, research_config = %s::jsonb WHERE id = %s",
                    (strategy[0], json.dumps(strategy[1]), task_id),
                )
            conn.execute(
                """
                INSERT INTO task_checkpoint
                    (task_id, stage, plan, findings, draft, critic_round, critic_rounds, used_tokens, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (task_id) DO UPDATE SET
                    stage = EXCLUDED.stage,
                    plan = EXCLUDED.plan,
                    findings = EXCLUDED.findings,
                    draft = EXCLUDED.draft,
                    critic_round = EXCLUDED.critic_round,
                    critic_rounds = EXCLUDED.critic_rounds,
                    used_tokens = EXCLUDED.used_tokens,
                    updated_at = now()
                """,
                (
                    task_id,
                    stage,
                    json.dumps(plan, ensure_ascii=False) if plan is not None else None,
                    json.dumps(findings, ensure_ascii=False) if findings is not None else None,
                    draft,
                    critic_round,
                    json.dumps(critic_rounds, ensure_ascii=False) if critic_rounds is not None else None,
                    used_tokens,
                ),
            )
            conn.commit()

    def load_checkpoint(self, task_id: int) -> dict | None:
        """读取任务检查点；不存在返回 None。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT stage, plan, findings, draft, critic_round, critic_rounds, used_tokens "
                "FROM task_checkpoint WHERE task_id = %s",
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "stage": row[0],
            "plan": json.loads(row[1]) if row[1] else {},
            "findings": json.loads(row[2]) if row[2] else [],
            "draft": row[3] or "",
            "critic_round": row[4] or 0,
            "critic_rounds": json.loads(row[5]) if row[5] else [],
            "used_tokens": row[6] or 0,
        }

    def save_report(self, task_id: int, report: str) -> None:
        """保存最终报告内容。"""
        with self._connect() as conn:
            conn.execute(
                "UPDATE research_task SET report = %s, updated_at = now() WHERE id = %s",
                (report, task_id),
            )
            conn.commit()

    def task_history(self, user_id: int, page: int, page_size: int,
                     query: str = "", favorites_only: bool = False, mode: str | None = None) -> dict:
        """同一快照内计数、校正页码并返回元信息。关键词按字面值匹配。"""
        where = "user_id = %s AND deleted_at IS NULL"
        params = [user_id]
        if mode:
            where += " AND research_mode = %s"
            params.append(mode)
        if favorites_only:
            where += " AND is_favorite"
        if query:
            where += " AND (strpos(lower(question), lower(%s)) > 0 OR strpos(lower(report), lower(%s)) > 0)"
            params.extend([query, query])
        with self._connect() as conn:
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            total = conn.execute(f"SELECT count(*) FROM research_task WHERE {where}", params).fetchone()[0]
            pages = max(1, (total + page_size - 1) // page_size)
            page = min(page, pages)
            rows = conn.execute(
                f"SELECT id, question, status, created_at, is_favorite, research_mode, resolved_mode FROM research_task WHERE {where} "
                "ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                [*params, page_size, (page - 1) * page_size],
            ).fetchall()
        items = [
            {"id": r[0], "question": r[1], "status": r[2], "created_at": r[3].isoformat(),
             "is_favorite": r[4], "research_mode": r[5], "resolved_mode": r[6]} for r in rows
        ]
        return {"items": items, "total": total, "page": page, "page_size": page_size, "pages": pages}

    def list_tasks(self, user_id: int, limit: int = 50) -> list[dict]:
        return self.task_history(user_id, 1, limit)["items"]

    def set_favorite(self, task_id: int, user_id: int, favorite: bool) -> bool:
        with self._connect() as conn:
            return conn.execute(
                "UPDATE research_task SET is_favorite = %s "
                "WHERE id = %s AND user_id = %s AND deleted_at IS NULL",
                (favorite, task_id, user_id),
            ).rowcount == 1

    def delete_history(self, task_id: int, user_id: int) -> str:
        """只删除已结束任务的历史入口，保留用量和同账号复用的网页来源。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM research_task WHERE id = %s AND user_id = %s "
                "AND deleted_at IS NULL FOR UPDATE", (task_id, user_id),
            ).fetchone()
            if not row:
                return "missing"
            if row[0] not in ("done", "failed", "cancelled"):
                return "active"
            conn.execute(
                "UPDATE research_task SET deleted_at = now(), is_favorite = false "
                "WHERE id = %s AND user_id = %s", (task_id, user_id),
            )
            return "deleted"

    def task_status_counts(self, user_id: int) -> dict:
        """按状态统计任务数量（用于队列/状态监控）。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) FROM research_task WHERE user_id = %s AND deleted_at IS NULL GROUP BY status", (user_id,)
            ).fetchall()
        return {r[0]: r[1] for r in rows}

    def fail_stale_running(self) -> int:
        """把卡在 running 状态的任务标记为 failed（worker 重启时清理僵尸）。"""
        with self._connect() as conn:
            cur = conn.execute(
                """UPDATE research_task SET status = 'failed', finished_at = now(), duration_estimated = true,
                    duration_ms = COALESCE(duration_ms, 0) + GREATEST(0, EXTRACT(EPOCH FROM
                        COALESCE((SELECT max(created_at) FROM task_trace WHERE task_id = research_task.id),
                                 updated_at) - COALESCE(started_at, created_at)) * 1000)::bigint
                    WHERE status = 'running'"""
            )
            conn.commit()
            return cur.rowcount

    def get_task(self, task_id: int, *, user_id: int | None = None) -> dict | None:
        """返回单个任务详情（问题、状态、报告、引用来源）。"""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, question, status, report, created_at, run_id, is_favorite, "
                "research_mode, resolved_mode, research_config FROM research_task "
                "WHERE id = %s AND user_id IS NOT DISTINCT FROM %s AND deleted_at IS NULL",
                (task_id, user_id),
            ).fetchone()
            if row is None:
                return None
            sources = conn.execute(
                """
                SELECT ts.citation_no, s.title, s.url
                FROM task_source ts
                JOIN source s ON s.id = ts.source_id
                WHERE ts.task_id = %s
                ORDER BY ts.citation_no
                """,
                (task_id,),
            ).fetchall()
        return {
            "id": row[0],
            "question": row[1],
            "status": row[2],
            "report": row[3],
            "created_at": row[4].isoformat(),
            "run_id": row[5],
            "is_favorite": row[6],
            "research_mode": row[7], "resolved_mode": row[8], "research_config": row[9],
            "sources": [{"citation_id": r[0], "title": r[1], "url": r[2]} for r in sources],
        }

    def add_trace(
        self,
        task_id: int,
        agent: str,
        kind: str,
        name: str,
        input_preview: str,
        output_preview: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int,
        cost: float,
        duration_ms: int,
    ) -> None:
        """记录一次 LLM/工具调用轨迹（可观测性）。"""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO task_trace
                    (task_id, agent, kind, name, input_preview, output_preview,
                     prompt_tokens, completion_tokens, total_tokens, cost, duration_ms)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (task_id, agent, kind, name, input_preview, output_preview,
                 prompt_tokens, completion_tokens, total_tokens, cost, duration_ms),
            )
            conn.commit()

    def list_trace(self, task_id: int) -> list[dict]:
        """列出任务所有轨迹（逐步明细）。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, agent, kind, name, input_preview, output_preview,
                       prompt_tokens, completion_tokens, total_tokens, cost, duration_ms, created_at
                FROM task_trace
                WHERE task_id = %s
                ORDER BY id
                """,
                (task_id,),
            ).fetchall()
        return [
            {
                "id": r[0], "agent": r[1], "kind": r[2], "name": r[3],
                "input_preview": r[4], "output_preview": r[5],
                "prompt_tokens": r[6], "completion_tokens": r[7], "total_tokens": r[8],
                "cost": r[9], "duration_ms": r[10], "created_at": r[11].isoformat(),
            }
            for r in rows
        ]

    def task_stats(self, task_id: int) -> dict:
        """汇总任务的 token / 成本 / 耗时，并按 agent 分组。"""
        with self._connect() as conn:
            totals = conn.execute(
                """
                SELECT COALESCE(SUM(prompt_tokens), 0), COALESCE(SUM(completion_tokens), 0),
                       COALESCE(SUM(total_tokens), 0), COALESCE(SUM(cost), 0),
                       COALESCE(SUM(duration_ms), 0), COUNT(*)
                FROM task_trace WHERE task_id = %s
                """,
                (task_id,),
            ).fetchone()
            rows = conn.execute(
                """
                SELECT agent, SUM(total_tokens), SUM(cost), SUM(duration_ms), COUNT(*)
                FROM task_trace WHERE task_id = %s GROUP BY agent ORDER BY agent
                """,
                (task_id,),
            ).fetchall()
        return {
            "prompt_tokens": totals[0],
            "completion_tokens": totals[1],
            "total_tokens": totals[2],
            "total_cost": totals[3],
            "total_duration_ms": totals[4],
            "calls": totals[5],
            "by_agent": {
                r[0]: {"tokens": r[1], "cost": r[2], "duration_ms": r[3], "calls": r[4]}
                for r in rows
            },
        }


def _vec_str(v: list[float]) -> str:
    """把向量转成 pgvector 接受的 '[0.1,0.2,...]' 字符串。"""
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"
