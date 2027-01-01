"""轻量输出质量评测：固定问题集跑真实流水线 + 引用完整性校验 + LLM-as-judge 打分。

用法（在 backend 目录下执行）：
    .venv/Scripts/python.exe eval/run_eval.py             # 跑 questions.json 里全部问题
    .venv/Scripts/python.exe eval/run_eval.py --limit 3   # 只跑前 3 个
    .venv/Scripts/python.exe eval/run_eval.py --skip-judge  # 只跑流水线 + 引用校验，不打分

流程：对每个问题 → 建 task → 跑真实多智能体流水线 → 取报告/引用/成本
      → 程序化校验引用完整性（编造引用率）→ LLM-as-judge 按 rubric 打分 → 汇总。

结果写到 eval/results/<时间戳>.json，并在控制台打印汇总表。
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path


# Windows 下 stdout/stderr 默认可能是 GBK，强制 UTF-8 避免中文日志乱码
# （stderr 也要改：retry 里的 logger.warning 走 stderr）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]  # backend/
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.core.llm.deepseek import DeepSeekProvider
from app.core.research_strategy import Options, snapshot
from app.evaluation.database import ensure_eval_db
from app.evaluation.runner import execute
from app.rag.embedding import FastEmbedEmbedder
from app.rag.store import VectorStore

QUESTIONS_FILE = Path(__file__).parent / "questions.json"
RESULTS_DIR = Path(__file__).parent / "results"


async def run_one(store, config, dependencies, q):
    print(f"[eval] 开始：{q['question']}", flush=True)
    result = dict(id=q["id"], question=q["question"], type=q["type"], requested_mode=config["mode"])

    async def save(status, data, score=None):
        result.update(data, status=status)
        if score:
            result["judge"] = score
        return True

    research = q["type"] != "simple"
    question = dict(q, expected="research" if research else "simple", citation=research, web=research)
    await execute(store, config, dict(question=question, data={}), save, *dependencies)
    print(f"[eval] 结束：{q['question']} -> {result['status']}", flush=True)
    return result


async def main(skip_judge: bool, limit: int, mode: str) -> None:
    settings = get_settings()
    store = VectorStore(ensure_eval_db(settings), settings.embedding_dim)
    store.init_schema()

    def provider(name):
        return DeepSeekProvider(settings.deepseek_api_key, settings.deepseek_base_url, name,
                                settings.llm_timeout, settings.llm_retries)

    dependencies = (FastEmbedEmbedder(settings.embedding_model, settings.embedding_dim),
                    provider(settings.deepseek_model), provider(settings.eval_judge_model or settings.deepseek_model))
    config = dict(mode=mode, strategy=snapshot(mode, Options()), timeout=settings.task_timeout, judge=not skip_judge)
    questions = json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))
    if limit:
        questions = questions[:limit]
    print(f"[eval] 共 {len(questions)} 个问题，开始跑…", flush=True)

    results = []
    for q in questions:
        results.append(await run_one(store, config, dependencies, q))

    print("\n" + "=" * 70)
    print("评测汇总")
    print("=" * 70)
    dims = ["relevance", "accuracy", "citation", "completeness", "structure"]
    score_map = {d: [] for d in dims}
    total_fab = 0
    for r in results:
        j = r.get("judge") or {}
        if r.get("status") == "done":
            fab = r.get("citations", {}).get("fabricated", [])
            total_fab += len(fab)
            parts = [
                f"相关={j.get('relevance', '-')}",
                f"准确={j.get('accuracy', '-')}",
                f"引用={j.get('citation', '-')}",
                f"完整={j.get('completeness', '-')}",
                f"结构={j.get('structure', '-')}",
                f"编造={len(fab)}",
                f"耗时={r.get('elapsed_s')}s",
            ]
            print(f"[{r['id']}] ({r['type']}) {r['question']}")
            print(f"      {'  '.join(parts)}")
            for d in dims:
                v = j.get(d)
                if isinstance(v, (int, float)):
                    score_map[d].append(v)
        else:
            print(
                f"[{r['id']}] ({r['type']}) {r['question']} -> {r['status']}: "
                f"{r.get('error', '')}"
            )
    print()
    print("各维度平均分（仅统计已打分的项）：")
    for d in dims:
        vals = score_map[d]
        avg = f"{sum(vals) / len(vals):.2f}" if vals else "  -"
        print(f"  {d:<12} {avg}  (n={len(vals)})")
    print(f"  编造引用总数        {total_fab}")

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n结果已保存：{out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="DeepResearch 输出质量评测")
    parser.add_argument("--skip-judge", action="store_true", help="只跑流水线 + 引用校验，不做 LLM 打分")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 个问题（0 = 全部）")
    parser.add_argument("--mode", choices=["auto", "quick", "standard", "deep"], default="auto")
    args = parser.parse_args()
    asyncio.run(main(args.skip_judge, args.limit, args.mode))
