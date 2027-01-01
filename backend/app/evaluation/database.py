import json
from functools import lru_cache
from pathlib import Path

import psycopg
from psycopg.conninfo import make_conninfo, conninfo_to_dict
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import HTTPException

from app.core.config import get_settings
from app.rag.store import VectorStore
from .models import Question


def ensure_eval_db(settings):
    if conninfo_to_dict(settings.db_url).get("dbname") == "deepsearch_eval":
        raise RuntimeError("评测库必须独立于业务数据库")
    with psycopg.connect(make_conninfo(settings.db_url, dbname="postgres"), autocommit=True) as c:
        try:
            if not c.execute("SELECT 1 FROM pg_database WHERE datname='deepsearch_eval'").fetchone():
                c.execute("CREATE DATABASE deepsearch_eval")
        except psycopg.errors.DuplicateDatabase:
            pass
    return make_conninfo(settings.db_url, dbname="deepsearch_eval")


def connect(dsn):
    return psycopg.connect(dsn, row_factory=dict_row)


def initialize(dsn, dim):
    VectorStore(dsn, dim).init_schema()
    with connect(dsn) as c:
        c.execute("SELECT pg_advisory_xact_lock(73192215)")
        c.execute("""
            CREATE TABLE IF NOT EXISTS eval_dataset (
                id BIGSERIAL PRIMARY KEY, owner BIGINT NOT NULL, name TEXT NOT NULL,
                version INT NOT NULL DEFAULT 1, builtin BOOLEAN DEFAULT false, deleted BOOLEAN DEFAULT false
            );
            CREATE UNIQUE INDEX IF NOT EXISTS eval_builtin ON eval_dataset(owner) WHERE builtin;
            CREATE TABLE IF NOT EXISTS eval_question (
                dataset_id BIGINT REFERENCES eval_dataset, version INT, position INT, body JSONB NOT NULL,
                PRIMARY KEY(dataset_id,version,position)
            );
            CREATE TABLE IF NOT EXISTS eval_run (
                id BIGSERIAL PRIMARY KEY, owner BIGINT NOT NULL, name TEXT NOT NULL, config JSONB NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued', generation INT NOT NULL DEFAULT 0,
                created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now()
            );
            CREATE INDEX IF NOT EXISTS eval_owner ON eval_run(owner,id DESC);
            CREATE TABLE IF NOT EXISTS eval_result (
                id BIGSERIAL PRIMARY KEY, run_id BIGINT REFERENCES eval_run, position INT, repeat INT,
                status TEXT NOT NULL DEFAULT 'pending', question JSONB NOT NULL, task_id INT REFERENCES research_task,
                data JSONB NOT NULL DEFAULT '{}', previous JSONB NOT NULL DEFAULT '[]',
                UNIQUE(run_id,position,repeat)
            );
            CREATE TABLE IF NOT EXISTS eval_score (
                result_id BIGINT PRIMARY KEY REFERENCES eval_result, body JSONB NOT NULL
            );
        """)
    return dsn


@lru_cache
def database():
    cfg = get_settings()
    return initialize(ensure_eval_db(cfg), cfg.embedding_dim)


def put_questions(c, dataset_id, version, questions):
    with c.cursor() as cursor:
        cursor.executemany("INSERT INTO eval_question VALUES (%s,%s,%s,%s)",
                           [(dataset_id, version, i, Jsonb(q.model_dump())) for i, q in enumerate(questions, 1)])


def datasets(c, uid):
    seed = c.execute("""INSERT INTO eval_dataset(owner,name,builtin) VALUES (%s,'基础能力评测集',true)
                        ON CONFLICT DO NOTHING RETURNING id""", (uid,)).fetchone()
    if seed:
        path = Path(__file__).resolve().parents[2] / "eval/questions.json"
        questions = []
        for row in json.loads(path.read_text(encoding="utf8")):
            row.pop("id", None)
            research = row["type"] != "simple"
            questions.append(Question(**row, expected="research" if research else "simple", web=research, citation=research))
        put_questions(c, seed["id"], 1, questions)
    return c.execute("""
        SELECT d.id,d.name,d.version,jsonb_agg(q.body ORDER BY q.position) questions
        FROM eval_dataset d JOIN eval_question q ON d.id=q.dataset_id AND d.version=q.version
        WHERE d.owner=%s AND NOT deleted GROUP BY d.id ORDER BY d.id DESC
    """, (uid,)).fetchall()


def get_run(c, uid, rid, lock=False):
    row = c.execute("""SELECT *, updated_at < now() - interval '2 minutes' AS stale FROM eval_run
                       WHERE id=%s AND owner=%s""" + (" FOR UPDATE" if lock else ""), (rid, uid)).fetchone()
    if not row:
        raise HTTPException(404, "评测任务不存在")
    return row


def results(c, rid, full=False):
    fields = "r.question,r.data,r.previous" if full else """
        r.question->>'question' AS title, r.data->'error' AS error, r.data->'elapsed_s' AS elapsed_s"""
    return c.execute(f"""
        SELECT r.id,r.position,r.repeat,r.status,{fields},s.body AS score
        FROM eval_result r LEFT JOIN eval_score s ON r.id=s.result_id
        WHERE run_id=%s ORDER BY repeat,position
    """, (rid,)).fetchall()
