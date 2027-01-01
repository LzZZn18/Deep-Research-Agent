# DeepResearch · 多智能体深度研究 Agent

输入一个问题，自动完成「规划 → 并行检索 → 写作 → 审核」的完整研究流程，产出一份**带引用来源**的结构化研究报告。

基于 DeepSeek 大模型 + RAG（PostgreSQL/pgvector）+ 任务队列（Redis/arq），支持断点恢复、实时进度流、Token 成本控制。

---

## ✨ 核心特性

- **账号与个人空间**：注册后自动登录，支持用户名或邮箱登录、编辑资料、修改密码和退出。每个账号单独管理任务、历史报告、队列统计、网页缓存和向量库。
- **多智能体流水线**：`Planner → 并行 Researcher → Writer ⇄ Critic`，Critic 打回后 Writer 改写，直到通过或达到最大轮数。
- **简单问题快路径**：Planner 判定为事实/定义类问题时直接回答，不搜索、不抓取、不审核，省 Token 省时间。
- **RAG 检索增强**：网页抓取后切片入库（pgvector），用 BGE 中文 embedding 做语义检索，报告每个结论都标注引用编号 `[n]` 并溯源到真实来源。
- **断点恢复**：每个阶段（规划 / 研究 / 写作 / 审核）都写入 checkpoint，中断后从断点续跑，不重做已完成阶段。
- **实时进度流**：worker 通过 Redis pub/sub 发布进度事件，后端转成 SSE 推给前端，规划、研究员、工具调用、审核实时可见。
- **任务队列**：Redis + arq 异步队列，支持多任务并发、失败自动重试、优雅停机、队列状态监控。
- **成本控制**：Token 预算超限自动中止、LLM/工具超时重试、按 Agent 统计 Token/成本/耗时。
- **导出**：研究报告一键导出 Word / PDF。

---

## 🏗 系统架构

```mermaid
flowchart LR
    subgraph Client[前端 Vue 3]
        UI[研究界面 / 历史记录]
    end

    subgraph Backend[后端 FastAPI]
        API[REST + SSE 端点]
    end

    subgraph Queue[任务队列 Redis]
        Q[arq 队列]
        PS[Pub/Sub 频道]
    end

    subgraph Worker[Worker 进程]
        ORCH[编排流水线]
    end

    subgraph Data[数据层]
        DB[(PostgreSQL + pgvector)]
    end

    LLM[DeepSeek API]
    WEB[互联网 Tavily]

    UI -->|提交问题 / 订阅进度| API
    API -->|入队| Q
    Q -->|消费| ORCH
    ORCH -->|LLM 调用| LLM
    ORCH -->|搜索/抓取| WEB
    ORCH -->|发布进度| PS
    PS -->|转发| API
    API -->|SSE 实时进度| UI
    ORCH <-->|checkpoint / 向量 / 报告| DB
```

## 🔄 研究流水线

```mermaid
flowchart TB
    P[Planner 规划<br/>判断复杂度 + 拆 2~3 个子问题] -->|复杂问题| R
    P -->|简单问题| D[直接回答]
    R[Researcher 并行研究<br/>搜索 → 抓取 → 语义检索] --> W
    W[Writer 撰写报告<br/>带引用编号] --> C{Critic 审核}
    C -->|打回| W
    C -->|通过| OUT[输出最终报告]
```

---

## 🛠 技术栈与选型

| 层 | 技术 | 选型理由 |
|----|------|----------|
| LLM | DeepSeek（`deepseek-chat`） | OpenAI 兼容协议，httpx 手写调用不依赖 SDK，成本低 |
| 搜索 | Tavily | 面向 Agent 的搜索 API，返回结构化结果 |
| 向量库 | PostgreSQL + pgvector | 复用已有数据库，避免引入独立向量服务 |
| Embedding | fastembed + BGE（`bge-small-zh-v1.5`） | 本地离线推理，零成本；中文效果好，512 维 |
| 任务队列 | Redis + arq | arq 是 asyncio 原生队列，与 FastAPI 技术栈一致 |
| 后端 | FastAPI + uvicorn | 异步高性能，原生支持 SSE |
| 认证 | Argon2id、PyJWT、Redis | 密码哈希、会话撤销与刷新令牌轮换 |
| 前端 | Vue 3 + Pinia + Vue Router + Vite + ECharts | 响应式驱动实时进度，构建快 |
| 导出 | docx / html2pdf.js | 前端直接生成，无需后端渲染 |

---

## 🚀 快速开始

### 首次配置

两种运行方式均从 `backend/.env` 读取配置。首次使用时复制 `backend/.env.example` 为 `backend/.env`，已有配置请保留。用以下命令生成随机签名密钥，将输出填到 `JWT_SECRET`。同一部署的所有 API 实例应使用相同的值。更换密钥后需要重新登录。

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

账号功能需要 PostgreSQL 15+（含 pgvector，Compose 使用 16）和 Redis。提交研究任务还需要 `DEEPSEEK_API_KEY` 和 `TAVILY_API_KEY`。不要提交 `backend/.env`。

### 方式一：Docker 一键启动（推荐）

```bash
docker compose up -d --build
```

启动后访问 `http://localhost`（前端）、`http://localhost:8000/docs`（API 文档）。

### 方式二：本地开发

```bash
# 1. 启动基础设施
docker compose up -d db redis

# 2. 后端（终端 A）
cd backend
python -m venv .venv && .venv/Scripts/activate   # Windows；Linux 用 source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# 3. Worker（终端 B）
cd backend
.venv/Scripts/python -m app.worker

# 4. 前端（终端 C）
cd frontend
npm install
npm run dev
```

前端默认跑在 `http://localhost:5173`（Vite 已配置 `/api` 代理到 8000）。

---

## 账号与数据隔离

首次打开网页会跳转到 `/login`。在 `/register` 输入用户名、邮箱和两次密码，注册成功后会自动登录。用户名为 2 至 50 个字母、汉字、数字、下划线或短横线，密码为 8 至 128 个字符。用户名和邮箱分别忽略大小写判重。本版本不发送邮件，也不提供邮箱验证或找回密码。

- 侧栏底部的账号菜单可进入 `/profile` 编辑用户名和邮箱，查看注册时间和最近登录时间。进入“账号安全”可修改密码、退出当前设备或确认退出所有设备。改密会让所有设备的旧会话失效。退出不会取消已提交的后台研究。
- API 和 Worker 自动补齐表结构。升级前请备份数据库，待在途任务结束后同步更新两个服务。旧任务和旧来源的 `user_id` 保留为空，不会自动分给新账号。旧数据仍在数据库中，网页仅列出登录账号的任务。
- 任务详情 `/tasks/:id` 支持刷新恢复。任务查询、进度流、取消和续跑均校验归属，访问其他用户的任务返回 404。来源按用户和 URL 去重，长期库只在同一账号内复用。
- 本地使用 Vite 或 Nginx 同源代理 `/api`。Compose 默认只将数据库、Redis 和 API 端口映射至本机，网页入口为 80 端口。HTTPS 部署设置 `COOKIE_SECURE=true`。

### 研究模式与高级设置

在「新研究」输入框下方选择模式。默认使用自动模式，Planner 可直接回答简单问题，也可以选择快速、标准或深度研究。手动选择会跳过直接回答分支，进入研究流程。

| 模式 | 子问题上限 | 每位研究员最大步数（含最后的总结） | 审核轮数上限 |
|---|---:|---:|---:|
| 快速研究 | 2 | 3 | 0 |
| 标准研究 | 4 | 5 | 1 |
| 深度研究 | 8 | 8 | 3 |

高级设置支持语言、篇幅、风格、子问题上限（1–8）和审核轮数上限（0–3）。切换模式时保留报告格式，重置两个上限。自动模式直接回答时不拆题、不审核。报告格式由提示词引导，研究仍受单任务 Token 预算和超时限制。

`POST /api/research` 仍兼容仅传 `question`。可选 `research_mode` 为 `auto`、`quick`、`standard`、`deep`。示例请求如下。

```json
{
  "question": "比较两种向量检索方案的适用场景",
  "research_mode": "deep",
  "options": {
    "language": "zh",
    "length": "detailed",
    "style": "technical",
    "max_sub_questions": 6,
    "max_critic_rounds": 2
  }
}
```

- `language` 支持 auto、zh、en，`length` 支持 brief、standard、detailed，`style` 支持 general、academic、business、technical。
- 创建时保存策略快照，规划完成后与断点一起保存实际模式和参数。续跑沿用已保存配置。历史任务保留原执行逻辑。升级需重启 API 和 Worker，自动添加数据库字段。
- 历史列表按所选模式筛选（如 `GET /api/tasks?mode=auto`）。详情展示实际模式和上限。仅在最近的同题结果与当前设置一致时提示复用。
- 数据分析按实际策略比较，自动模式下直接回答单列，尚未确定策略的自动任务归入「自动（未定）」。升级前的记录归入「历史模式」。

### 数据分析

登录后点击侧栏「数据分析」进入 `/dashboard`。默认显示全部历史，可切换近 7 天、近 30 天或自定义日期（北京时间，包含首尾两天）。点击任务状态条查看对应任务，资源排行可按 Token、预估费用或完成耗时排序。

- 消耗按模型调用发生日期归集，与个人用量中心一致。研究员合并展示。智能体模型耗时可包含并行调用，不能直接用来计算研究总耗时。
- 任务按最终结束日期归集。成功率为完成数除以完成与失败之和，分母为零时显示「—」。状态占比还包含已取消任务。续跑时以最新状态为准。
- 平均和最长耗时仅统计完成任务。新版 worker 从认领到结束逐轮累计，不含排队和两轮之间的暂停。旧数据使用创建到最后更新时间估算。异常停机的轮次参考最近调用时间估算。已删除任务只保留统计，隐藏标题与链接。
- `GET /api/dashboard/overview` 返回当前用户的指标、趋势、智能体和状态分布。`GET /api/dashboard/ranking` 支持 `metric=tokens|cost|duration`，传入 `status=done|failed|cancelled` 时返回分页明细。两个接口共用 `period=all|7d|30d|custom`，自定义日期需提供 `start`、`end`（YYYY-MM-DD）。

升级时重启 API 和 worker，初始化会自动补齐计时字段，无需清空 PostgreSQL。

### 个人用量中心

进入 `/profile#usage`，选择累计、本月或今日，查看输入 Token、输出 Token、总 Token 和人民币预估费用。展开“各 Agent 用量”可查看各角色的消耗。消费明细按研究汇总，点击问题可打开详情。

按北京时间归集 `task_trace` 中已记录的模型调用。跨日任务按每次调用的记录时间分别计入。失败、取消、删除前已经发生的用量也会保留，已删除的研究隐藏问题和链接。费用使用调用时的预估值，实际金额以供应商账单为准。

### 管理历史记录

侧栏按创建时间从新到旧展示，每页 10 条。输入关键词可搜索问题和报告正文，点击“已收藏”可在收藏范围内继续搜索。点击星标收藏或取消收藏。

点击垃圾桶后需要再次确认。排队中或执行中的任务请先取消。删除采用软删除，记录会从列表、详情和重复问题查询中移除，调用用量和来源数据保留。页面暂不提供恢复入口。

| 方法 | 接口 | 用法 |
|---|---|---|
| GET | `/api/tasks?page=1&page_size=10` | 可选 `q`、`favorites_only=true`。返回 `items`、`total`、`page`、`page_size`、`pages`。不传参数沿用旧版数组格式。 |
| PUT | `/api/tasks/{id}/favorite` | JSON 请求体 `{"is_favorite": true}`，传 `false` 取消收藏 |
| DELETE | `/api/tasks/{id}` | 删除已结束的研究记录 |

### 调用接口

`/api/auth` 下的写请求需带 `X-Requested-With: DeepResearch`。注册、登录、刷新成功时返回 `access_token` 和用户资料，同时写入仅限 `/api/auth` 的 HttpOnly、SameSite=Strict 刷新 Cookie。客户端仅在内存中保存访问令牌。需要认证的请求（含任务 SSE）通过 `Authorization: Bearer <access_token>` 传递令牌。

| 方法 | 路径 | 输入与行为 |
|---|---|---|
| POST | `/api/auth/register` | `username`、`email`、`password`，注册并登录 |
| POST | `/api/auth/login` | `identifier`（用户名或邮箱）、`password` |
| POST | `/api/auth/refresh` | 携带刷新 Cookie，原刷新令牌仅可成功轮换一次 |
| POST | `/api/auth/logout` | 携带刷新 Cookie，撤销当前会话 |
| POST | `/api/auth/logout-all` | 使该账号所有现有会话失效 |
| GET | `/api/users/usage` | `period` 可选 `all`、`month`、`today`，`page` 从 1 开始，`page_size` 默认 8。汇总与 Agent 数据涵盖整个所选时段，仅明细分页。 |
| GET | `/api/auth/me` | 返回当前账号资料 |
| PUT | `/api/auth/profile` | 提交 `username` 和 `email` |
| PUT | `/api/auth/password` | 提交 `current_password` 和 `new_password` |

## 🧪 运行测试

后端测试使用独立的 `deepsearch_test` 数据库，测试前后会清空该库中的项目表。会话测试使用独立的随机 Redis 键前缀。测试不会调用真实 LLM 或搜索服务。前端测试使用 Node.js 20+。

```bash
# 1. 启动数据库（测试会自动创建独立的 deepsearch_test 库，不污染开发数据）
docker compose up -d db redis

# 2. 安装测试依赖
cd backend
pip install -r requirements-dev.txt

# 3. 运行
python -m pytest          # 全量
python -m pytest -v       # 详细输出

# 4. 前端状态测试、Vue 页面测试与生产构建
cd ../frontend
npm ci
npm test
npm run build
```

覆盖范围：

| 文件 | 覆盖 |
|------|------|
| `tests/test_auth.py` | 注册、登录、资料、改密、轮换、登录限流、任务与来源隔离 |
| `tests/test_cancellation.py` | 取消、断点续跑和并发收尾 |
| `tests/test_store.py` | 状态机（`start_if_pending` / `finish_if_running` 的条件更新）、断点往返、引用编号复用、僵尸任务清理 |
| `tests/test_pipeline.py` | 用 `FakeProvider` 冒充 LLM，跑通 Planner→Researcher→Writer⇄Critic 全链路、简单问题快路径、工具调用循环 |

> 单元测试只验证「代码逻辑对不对」；想验证「产出的报告好不好」，见下一节「输出质量评测」。

---

## 📊 输出质量评测（LLM-as-judge）

固定问题集跑**真实**流水线（真实 LLM + 真实搜索），再用 LLM 作为裁判给报告打分，并程序化校验引用完整性——量化「这个 Agent 产出质量如何」，也能在每次改动后对比回归。

### 网页评测中心

登录后从侧栏打开 `/evaluations`。首次进入自动从 `backend/eval/questions.json` 复制个人基础题集。使用项目已有的 PostgreSQL 服务和 Redis 队列，需要 API 和 Worker 同时升级。首次使用会尝试创建独立库 `deepsearch_eval`，账号需要建库权限，或由管理员预建并开放访问。数据库包含题目、实验、报告、原文节选及追踪数据，备份时一并考虑。评测不计入个人研究历史和日常用量。

1. 在「评测集」编辑参考答案、关键点、题型、难度、预期模式、联网和引用要求。每次保存产生新版本，删除只隐藏题集，历史实验保留快照。
2. 在「新建评测」选择题集、研究模式、审核上限、并行题数（1–4）、重复轮次（1–5），按需开启模型评分。每个实验占用一个 Worker 作业槽。建议先用 1 道题、1 轮、并发 1 验证。**真实运行会产生模型和搜索费用，关闭裁判仍会运行研究。** 请勿提交不适合发送给模型或搜索服务的内容。
3. 打开任务查看实时进度。可取消、继续、重试单题或失败项。中断超过两分钟可手动恢复。已完成题保留，未完成研究按题重新执行，评分失败只重试裁判。已有外部请求可能产生费用。
4. 报告可导出完整 JSON 或单题 CSV，展示雷达图、得分、分数分布、智能体消耗及调用明细。「实验对比」可选择 2–4 个实验，同一题集同一版本支持逐题对照。建议固定裁判、题集版本和轮次，每次只改一个变量。代码与提示词版本为内容指纹，恢复时使用当前部署的程序。

题集导入支持 JSON 数组、含 `questions` 的 JSON 对象或使用以下表头的 UTF-8 CSV。每集 1–100 题，必填字段为 `question`。关键点用竖线或换行分隔。预期行为可为空或 simple、research、quick、standard、deep，research 接受任一联网研究模式，是否调用搜索工具单独检查。

```csv
question,type,difficulty,key_points,answer,expected,web,citation
什么是向量数据库？,概念,easy,向量存储|相似度检索,,simple,false,false
比较 HNSW 和 IVF,对比,hard,召回率|延迟|内存,,research,true,true
```

裁判默认跟随 `DEEPSEEK_MODEL`，可通过 `backend/.env` 中的 `EVAL_JUDGE_MODEL` 指定同一 API 的另一个模型。综合分按相关性 20%、准确性 25%、引用 20%、完整性 20%、结构 15% 换算为百分制。无需引用且无引用时删除该项并重新归一化。要求引用却完全缺失时该项为 1 分。裁判至多接收前 20 个来源各自首段的前 700 字，无法全面核实原文。编号有效仅表示对应来源存在。工具成功率按调用结果的错误提示判断。

综合均分只含评分成功题，研究成功按有报告计算，失败和超时计入已执行分母，取消不计入。平均耗时和 P50/P95 只含已产出报告的研究时间。费用按已记录模型用量估算，研究与裁判分列，包含重试，不含搜索服务账单。JSON 可查看重试历史。

### 命令行运行

命令行与网页复用单题执行和评分逻辑，结果仍保存为本地 JSON，不自动归入网页账号。

```bash
# 1. 启动数据库（评测自动创建独立的 deepsearch_eval 库，不污染开发数据）
docker compose up -d db

# 2. 运行（首次会从镜像下载 BGE 模型，之后走本地缓存）
cd backend
python eval/run_eval.py              # 跑 questions.json 全部问题
python eval/run_eval.py --mode quick --limit 3    # 快速模式只跑前 3 个
python eval/run_eval.py --skip-judge # 只跑流水线 + 引用校验，不做 LLM 打分
```

结果打印汇总表，并保存到 `backend/eval/results/<时间戳>.json`。

### 评分方式

- **LLM-as-judge 软指标**：裁判按 rubric 给报告逐维打 1~5 分（相关性 / 准确性 / 引用正确性 / 完整性 / 结构）。
- **引用完整性硬指标**（程序化、非 LLM 主观）：解析报告里所有 `[n]`，逐个核对是否对应真实入库来源，统计「编造引用」数——这是衡量 RAG Agent 是否幻觉的核心指标。

### 基线结果（10 题，`deepseek-chat`）

| 维度 | 平均分 |
|------|--------|
| 相关性 | 5.00 |
| 准确性 | 4.80 |
| 引用正确性 | 4.71 |
| 完整性 | 5.00 |
| 结构 | 4.90 |

**编造引用：0 / 10 题**（所有 `[n]` 都对应真实来源）。

> 裁判与作者暂用同一模型，LLM-as-judge 存在自我偏好、分数可能略偏高，作为内部基线参考；若要对外背书，建议裁判换更强/不同模型。
>
> 评测还暴露了 **Planner 复杂度判断的非确定性**：同一问题在不同轮次可能被判为 `simple`（直接回答）或 `research`（检索作答），可用于后续针对性调优。

---

## ⚙️ 配置说明（`backend/.env`）

| 变量 | 说明 |
|------|------|
| `JWT_SECRET` | API 签名密钥，至少 32 字节的随机值 |
| `ACCESS_MINUTES` / `REFRESH_DAYS` | 访问令牌有效期和刷新令牌轮换后的有效期，默认 15 分钟和 7 天 |
| `COOKIE_SECURE` | HTTPS 环境设为 true，本地 HTTP 默认 false |
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥（必填） |
| `TAVILY_API_KEY` | Tavily 搜索密钥（必填） |
| `DB_URL` | PostgreSQL 连接串（默认本机 pgvector） |
| `REDIS_URL` | Redis 连接串 |
| `EMBEDDING_MODEL` / `EMBEDDING_DIM` | BGE 模型与维度（默认 `bge-small-zh-v1.5` / 512） |
| `WORKER_CONCURRENCY` | worker 并发研究任务数（默认 2） |
| `TASK_RETRIES` | 研究失败自动重试次数（默认 1） |
| `TASK_TIMEOUT` | 单任务整体超时（秒，默认 600） |
| `TOOL_TIMEOUT` / `TOOL_RETRIES` | 工具调用超时 / 重试 |
| `LLM_TIMEOUT` / `LLM_RETRIES` | LLM 调用超时 / 重试 |
| `TOKEN_BUDGET` | 单任务 Token 预算上限（默认 20 万） |

---

## 📁 目录结构

```
DeepSearch/
├── backend/
│   ├── app/
│       ├── main.py            # FastAPI 入口
│       ├── worker.py          # arq 后台 worker（消费队列、跑流水线）
│       ├── api/               # auth.py 账号、tasks.py 研究任务与 SSE
│       ├── repositories/      # 用户读写
│       ├── agent/
│       │   ├── orchestrator.py # 流水线编排 + 断点恢复
│       │   ├── loop.py         # 手写 tool-calling 循环
│       │   └── prompts.py      # Planner/Researcher/Writer/Critic 提示词
│       ├── core/
│       │   ├── config.py       # 配置
│       │   ├── llm/            # DeepSeek provider（流式 + 非流式）
│       │   ├── retry.py        # 超时重试
│       │   └── cost.py         # Token 成本计算
│       ├── rag/
│       │   ├── store.py        # pgvector 存储（checkpoint/trace/向量/报告）
│       │   ├── embedding.py    # fastembed BGE 嵌入
│       │   └── chunker.py      # 网页正文分块
│       └── tools/
│           ├── search.py       # Tavily 搜索
│           ├── fetch.py        # 网页抓取入库（含引用编号）
│           └── vector_search.py# 语义检索
│   ├── eval/                # 输出质量评测（questions.json + run_eval.py + results/）
│   └── tests/               # 单元测试（pytest）
├── frontend/
│   └── src/
│       ├── App.vue             # 页面布局
│       ├── views/              # 登录、注册、个人中心、研究与任务详情
│       ├── router/             # 路由与登录守卫
│       ├── stores/             # Pinia 账号与任务状态
│       ├── components/MarkdownView.vue
│       └── lib/                # sse.js（SSE 客户端）、export.js（导出）
└── docker-compose.yml          # db + redis + backend + worker + frontend
```

---

## 💡 几个关键工程决策

### 1. 断点恢复（checkpoint）

每个阶段完成后把中间产物（计划、各子问题发现、草稿、审核轮次、已用 Token）写入 `task_checkpoint` 表。中断后续跑时读取 checkpoint，跳过已完成阶段，**最多重复一次在跑的 LLM 调用**——既保证不丢进度，又避免重复计费。

### 2. 取消与并发的一致性

取消（`POST /tasks/{id}/cancel`）与 worker 是并发的，用**条件更新**保证正确性：
- `start_if_pending`：仅 `pending → running` 才执行，排队中被取消的任务不会被误启动；
- `finish_if_running`：仅 `running → done/failed` 才落终态，取消后的任务不会被覆盖回完成态。

### 3. 实时进度（Redis pub/sub + SSE）

worker 把每个进度事件 `PUBLISH` 到 `task:{id}:{run_id}` 频道，后端 SSE 端点先补发一份**快照**（让晚连入的客户端重建当前进度），再订阅频道转发增量事件。前端 SSE 断线时自动降级回轮询兜底。

### 4. 任务队列（arq）

`POST /research` 只做「建任务 + 入队」，立即返回；worker 异步消费。支持并发（`max_jobs`）、失败自动重试（从 checkpoint 断点继续）、优雅停机（`stop_grace_period`）、启动时清理卡住的僵尸任务。

---

## 📝 示例

```
输入：比较向量数据库与传统关系型数据库在语义检索方面的优劣

输出（节选）：
# 向量数据库 vs. 传统关系型数据库：语义检索能力比较报告

## 一、结论摘要
...（每个关键结论句尾标注 [1]、[2]）

## 参考来源
[1] 《向量数据库技术综述》 — https://...
[2] ...
```

---

## 📄 License

MIT
