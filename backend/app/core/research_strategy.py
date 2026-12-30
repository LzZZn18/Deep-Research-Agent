"""研究任务创建时冻结候选参数，规划后只保留选定的执行参数。"""
from typing import Literal

from pydantic import BaseModel, Field


Mode = Literal["auto", "quick", "standard", "deep"]
HistoryMode = Literal["auto", "quick", "standard", "deep", "legacy"]
PRESETS = {
    "quick": dict(max_sub_questions=2, researcher_steps=3, max_critic_rounds=0),
    "standard": dict(max_sub_questions=4, researcher_steps=5, max_critic_rounds=1),
    "deep": dict(max_sub_questions=8, researcher_steps=8, max_critic_rounds=3),
}


class Options(BaseModel, extra="forbid"):
    language: Literal["auto", "zh", "en"] = "auto"
    length: Literal["brief", "standard", "detailed"] = "standard"
    style: Literal["general", "academic", "business", "technical"] = "general"
    max_sub_questions: int | None = Field(None, strict=True, ge=1, le=8)
    max_critic_rounds: int | None = Field(None, strict=True, ge=0, le=3)


def snapshot(mode: Mode, options: Options) -> dict:
    params = options.model_dump(exclude_none=True)
    output = {k: params[k] for k in ("language", "length", "style")}
    if mode == "auto":
        return dict(output, options=params, presets=PRESETS)
    return dict(PRESETS[mode], **params, options=params)


def output_prompt(config):
    language = {"auto": "跟随原问题语言", "zh": "中文", "en": "英文"}[config["language"]]
    length = {"brief": "精简，突出结论", "standard": "标准，兼顾论据与结论",
              "detailed": "详细，展开证据、分析和局限性"}[config["length"]]
    style = {"general": "通用易懂", "academic": "学术，强调方法与局限",
             "business": "商业，强调决策与风险", "technical": "技术，强调实现与取舍"}[config["style"]]
    return f"\n最终回答要求：语言为{language}，篇幅为{length}，风格为{style}。"


def planner_prompt(mode, config):
    if mode == "auto":
        limits = "，".join(f"{k} 最多 {config.get('options', {}).get('max_sub_questions', v['max_sub_questions'])} 个"
                          for k, v in config["presets"].items())
        return (
            '你是研究规划者。只输出 JSON。无需联网的简单定义或常识可直接回答，'
            '格式为 {"complexity":"simple","direct_answer":"答案","sub_questions":[]}。'
            '其余问题必须研究。单一事实查证选 quick，多角度比较选 standard，'
            '复杂专业调研或多来源交叉验证选 deep。不确定时选 standard。'
            f'子问题限制：{limits}。' + output_prompt(config)
        )
    return f"你是研究规划者。必须联网研究，禁止直接回答。只输出 JSON。模式 {mode}，最多 {config['max_sub_questions']} 个子问题。"


PLAN_FORMAT = """
研究时输出 {"complexity":"research","mode":"standard","sub_questions":["子问题"],"direct_answer":""}，
将 mode 替换为所选模式。拆分至少一个相互独立、可并行的子问题，覆盖原问题。"""


def resolve(mode, config, plan, question):
    direct = plan.get("direct_answer")
    if mode == "auto" and plan.get("complexity") == "simple" and isinstance(direct, str) and direct.strip():
        settings = dict(config["options"], options=config["options"])
        settings.update(max_sub_questions=0, researcher_steps=0, max_critic_rounds=0)
        return "simple", settings, dict(complexity="simple", sub_questions=[], direct_answer=direct.strip())
    if mode == "auto":
        mode = plan.get("mode")
        if not isinstance(mode, str) or mode not in config["presets"]:
            mode = "standard"
        config = dict(config["presets"][mode], **config["options"], options=config["options"])
    questions = plan.get("sub_questions")
    valid = [q.strip() for q in questions if isinstance(q, str) and q.strip()] if isinstance(questions, list) else []
    selected = list(dict.fromkeys(valid))[:config["max_sub_questions"]]
    return mode, config, dict(complexity="research", sub_questions=selected or [question], direct_answer="")
