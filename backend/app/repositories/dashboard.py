from collections import defaultdict

import psycopg
from psycopg.rows import dict_row


# 调用按发生时间，任务按最后终态时间，避免跨日研究把费用全部算到结束日。
CALLS = """
    SELECT tr.task_id, tr.created_at::date AS day,
           CASE WHEN tr.agent ~ '^researcher-[0-9]+$' THEN 'researcher' ELSE tr.agent END AS agent,
           tr.prompt_tokens, tr.completion_tokens,
           COALESCE(NULLIF(tr.total_tokens, 0), tr.prompt_tokens + tr.completion_tokens) AS tokens,
           tr.cost::numeric AS cost, tr.duration_ms
    FROM task_trace tr JOIN research_task t ON t.id = tr.task_id
    WHERE t.user_id = %(uid)s AND tr.kind = 'llm' AND tr.created_at <= now()
      AND tr.created_at >= %(start)s AND tr.created_at < %(end)s
"""
TASKS = """
    SELECT t.id, t.status, COALESCE(t.resolved_mode, t.research_mode) AS strategy, COALESCE(t.finished_at, t.updated_at)::date AS day,
           t.duration_ms IS NULL OR t.duration_estimated AS estimated,
           COALESCE(t.duration_ms, GREATEST(0, EXTRACT(EPOCH FROM t.updated_at - t.created_at)*1000)::bigint) AS ms
    FROM research_task t
    WHERE t.user_id = %(uid)s AND t.status IN ('done', 'failed', 'cancelled')
      AND COALESCE(t.finished_at, t.updated_at) >= %(start)s
      AND COALESCE(t.finished_at, t.updated_at) < %(end)s
"""
TITLE = """
    CASE WHEN t.deleted_at IS NULL THEN t.id END AS task_id,
    CASE WHEN t.deleted_at IS NULL THEN t.question END AS question
"""


def metrics():
    return dict(done=0, failed=0, cancelled=0, ms=0, longest=0, tokens=0,
                prompt_tokens=0, completion_tokens=0, cost=0)


def summarize(row):
    outcomes = row['done'] + row['failed']
    return dict(tokens=row['tokens'], cost=float(row['cost']),
                prompt_tokens=row['prompt_tokens'], completion_tokens=row['completion_tokens'],
                avg_ms=round(row['ms'] / row['done']) if row['done'] else None,
                max_ms=row['longest'] if row['done'] else None,
                success=row['done'] / outcomes if outcomes else None)


def overview(conn, params):
    daily = defaultdict(metrics)
    total = metrics()
    agents = []
    calls = conn.execute(f"""
        WITH calls AS ({CALLS})
        SELECT day, agent, SUM(prompt_tokens) AS prompt_tokens, SUM(completion_tokens) AS completion_tokens,
               SUM(tokens) AS tokens, SUM(cost) AS cost, SUM(duration_ms) AS ms
        FROM calls GROUP BY GROUPING SETS ((day), (agent)) ORDER BY tokens DESC
    """, params)
    for row in calls:
        if row['day'] is None:
            agents.append(dict(agent=row['agent'], tokens=row['tokens'], cost=float(row['cost']), ms=row['ms']))
        else:
            for key in ('tokens', 'prompt_tokens', 'completion_tokens', 'cost'):
                daily[row['day']][key] = row[key]
                total[key] += row[key]

    groups = defaultdict(metrics)
    estimated = False
    tasks = conn.execute(f"""
        WITH tasks AS ({TASKS})
        SELECT day, status, CASE WHEN cp.plan IS JSON OBJECT THEN cp.plan::json->>'complexity' END AS mode,
               COUNT(*) AS n, SUM(ms) AS ms, MAX(ms) AS longest, BOOL_OR(estimated) AS estimated
        FROM tasks LEFT JOIN task_checkpoint cp ON cp.task_id = tasks.id
        GROUP BY day, status, mode
    """, params)
    for row in tasks:
        status = row['status']
        for target in (daily[row['day']], total, groups[row['mode']]):
            target[status] += row['n']
            if status == 'done':
                target['ms'] += row['ms']
                target['longest'] = max(target['longest'], row['longest'])
                estimated |= row['estimated']
    # 耗时与成功率按终态时间，平均消耗按区间内产生调用的任务计算。
    comparison = conn.execute(f"""
        WITH tasks AS ({TASKS}), calls AS ({CALLS}),
        outcomes AS (
            SELECT strategy, AVG(ms) FILTER (WHERE status='done') AS avg_ms,
                   AVG((status='done')::int) FILTER (WHERE status!='cancelled') AS success
            FROM tasks GROUP BY strategy
        ), usage AS (
            SELECT COALESCE(t.resolved_mode, t.research_mode) AS strategy,
                   SUM(c.tokens) / COUNT(DISTINCT t.id)::numeric AS avg_tokens,
                   SUM(c.cost) / COUNT(DISTINCT t.id) AS avg_cost
            FROM calls c JOIN research_task t ON t.id=c.task_id GROUP BY strategy
        )
        SELECT strategy, avg_ms, success, avg_tokens, avg_cost
        FROM outcomes FULL JOIN usage USING (strategy) ORDER BY strategy
    """, params).fetchall()
    ended = sum(total[k] for k in ('done', 'failed', 'cancelled'))
    return dict(comparison=comparison, summary=summarize(total), agents=agents, estimated=estimated,
                trends=[dict(day=day, **summarize(daily[day])) for day in sorted(daily)],
                modes={mode: summarize(groups[mode])['avg_ms'] for mode in ('simple', 'research')},
                status={k: total[k] / ended if ended else None for k in ('done', 'failed', 'cancelled')})


def listing(conn, params, metric, status, page):
    if status:
        rows = conn.execute(f"""
            WITH tasks AS ({TASKS})
            SELECT {TITLE}, tasks.day FROM tasks JOIN research_task t ON tasks.id = t.id
            WHERE tasks.status = %(status)s ORDER BY tasks.day DESC, t.id DESC LIMIT 11 OFFSET %(offset)s
        """, dict(params, status=status, offset=(page - 1) * 10)).fetchall()
        return dict(items=rows[:10], has_more=len(rows) > 10)

    if metric == 'duration':
        ranked = f"SELECT id, ms AS value, estimated FROM ({TASKS}) q WHERE status = 'done'"
    else:
        column = {'tokens': 'tokens', 'cost': 'cost'}[metric]
        ranked = f"""
            SELECT task_id AS id, SUM({column}) AS value, false AS estimated
            FROM ({CALLS}) q GROUP BY task_id HAVING SUM({column}) > 0
        """
    items = conn.execute(f"""
        WITH ranked AS ({ranked})
        SELECT {TITLE}, value, estimated FROM ranked JOIN research_task t ON ranked.id = t.id
        ORDER BY value DESC, t.id DESC LIMIT 5
    """, params).fetchall()
    return dict(items=items, has_more=False)


def query(dsn, uid, start, end, **filters):
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        conn.execute("SET LOCAL TIME ZONE 'Asia/Shanghai'")
        params = dict(uid=uid, start=start, end=end)
        return listing(conn, params, **filters) if filters else overview(conn, params)
