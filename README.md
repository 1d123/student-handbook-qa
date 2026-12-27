# 学生手册问答助手

用大白话问学校《学生手册》，十几秒内找到对应条款并给出原文依据。

广州铁路职业技术学院《学生手册（2024 版）》正文约 12.6 万字符（含 27 张表格），几十份制度汇编；清洗文本约 13.5 万字符、文件 2532 行（`parse_docx` 逻辑行 2470，段内换行导致差值）、309 个文本块。查"旷课怎么处分""奖学金什么条件"，通常只能翻 PDF 或 Ctrl+F 搜关键词，搜到的还常是目录页和交叉引用。这个项目把它做成能按语义检索、能定位条文、能说清出处的问答服务。

目标用户是本校学生和辅导员；同时这是我的求职主项目。

**在线演示**：http://8.163.83.123 （阿里云 ECS 2 核 4G / Ubuntu 22.04 免费试用；2026-12-24 从旧机迁入，自动释放 2027-02-09）

> 本次迁移与当前服务器信息见 [docs/迁移记录_2026-12-24.md](docs/迁移记录_2026-12-24.md)。

**GitHub**：https://github.com/1d123/student-handbook-qa

---

## 能做什么

- **普通问答**：混合检索（向量 + BM25）+ BGE 重排，流式输出，答案基于手册原文
- **Agent 模式**：模型自己决定"先按条号精确查"还是"先语义检索"，最多 6 步
- **多轮会话**：刷新页面历史不丢，聊天记录存 MySQL
- **用户反馈**：每次回答完成后，页面底部可对**当前这条**回答点 👍/👎（可填原因），落 MySQL + 结构化日志；刷新页面后历史回答不再显示反馈按钮
- **接口**：`/ask`（流式）、`/agent`（非流式 JSON）、`/health`（检查 DB 与向量库）、`/feedback`（提交/查询）；除 `/health` 外需带 `X-API-Key`。**公网只开放页面和 `/health`；`/ask`、`/agent`、`/feedback`、`/docs` 仅服务器本机可达**
- **兜底**：普通 RAG 模型调用超时/报错 → 返回降级提示；Agent 内部异常 → 自动降级普通 RAG，60 秒超时 → 504
- **日志**：请求方法、路径、状态码、耗时写入 `logs/app.log`

## 评测结果

50 道人工题，三种检索策略对比（详见 `docs/评测报告.md`）：

| 策略 | 命中（6 块候选内） | Hit@1 | Hit@3（最终前 3 块） |
|---|---|---|---|
| A 纯向量 | 50/50（100%） | 47/50（94%） | 49/50（98%） |
| B 向量 + BM25 | 50/50（100%） | 47/50（94%） | 50/50（100%） |
| **C B + BGE 重排（线上用）** | **50/50（100%）** | **49/50（98%）** | **50/50（100%）** |

> 数据来自 2026-11-26 重跑（50 题、309 块；两路各取 6 块，RRF 融合后截断到 6 块，再重排取前 3），原始结果见 `data/eval/eval_result.json`（已入库，可直接复核），指标定义见 `docs/评测报告.md`。第 29 题：A 的前 3 块排不进答案，B 靠 BM25 把它推进前 3；C 靠重排把 Hit@1 从 47 提到 49。

## 技术栈

| 环节 | 选型 |
|---|---|
| 界面 | Streamlit |
| 接口 | FastAPI + Uvicorn |
| 检索 | LangChain + Chroma + BM25（jieba）+ BGE 重排 |
| 大模型 | `qwen4-max`（DashScope OpenAI 兼容接口） |
| 向量模型 | `qwen3.7-text-embedding-flash` |
| 存储 | MySQL 8.0（会话）+ Chroma（向量） |
| 解析 | python-docx（正文 + 表格） |

## 目录结构

```
student-handbook-qa/
├─ src/
│  ├─ config.py          全局配置（路径/模型/参数/数据库）
│  ├─ ingestion.py       docx → 清洗 → 切分 → Chroma
│  ├─ retrieval.py       混合检索 + 重排 + 提示词 + 流式回答
│  ├─ memory.py          会话记忆（MySQL 版）
│  ├─ db.py              MySQL 连接层 + 建表 + 反馈存取
│  ├─ feedback.py        反馈落库 + 日志 + 可选企业微信通知
│  ├─ feedback_report.py 命令行查询反馈
│  ├─ agent.py           Agent（两个工具 + 降级）
│  ├─ logging_conf.py    日志配置
│  ├─ web_app.py         Streamlit 前端
│  └─ api/main.py        FastAPI 后端
├─ tests/                接口测试 + 评测脚本
├─ data/                 docx / 清洗文本 / 评测集 / 向量库（本地数据，未入库）
├─ docs/                 设计说明、评测报告、踩坑记录、反馈功能说明、审计修复记录
├─ deploy/               Dockerfile、nginx.conf
├─ 需求与设计.md
├─ 版本变更记录.md
└─ README.md
```

## 本机运行

> **首次启动注意**：重排模型 `BAAI/bge-reranker-base`（约 1.1GB）会在第一次检索/预热时从 hf-mirror 下载，
> 首次实测约 80 秒（视网速），之后走本地缓存。看到"预热中"卡住是正常现象，不是死机。
>
> **BM25 索引**：服务启动时由清洗文本重建（309 块，内存中，不落盘）；换手册重跑 `ingestion` 后重启服务即可。

> **数据准备**：手册 docx 未入库（体积 + 内部资料），需要自己放到 `data/raw/`，
> 文件名与 `src/config.py` 里的 `DOCX_PATH` 一致（默认：广州铁路职业技术学院学生手册2024版.docx）。

```powershell
# 本机环境名是 dwz_new；换成你自己的 conda 环境名
conda activate <你的环境名>
pip install -r requirements.txt
```

复制 `.env.example` 为 `.env`，然后配置：

| 键 | 说明 |
|---|---|
| `DASHSCOPE_API_KEY` | 阿里云百炼 API Key |
| `SERVICE_API_KEY` | 网页调后端使用的自定义 key |
| `DB_PASSWORD` | MySQL root 密码 |

准备数据库：

```sql
CREATE DATABASE IF NOT EXISTS handbook_qa CHARACTER SET utf8mb4;
```

```powershell
# 建表
python -m src.db

# 建索引（第一次或换手册时；会先清空旧集合，可重复执行）
python -m src.ingestion
```

启动（两个终端）：

```powershell
python -m uvicorn src.api.main:app --port 8000
python -m streamlit run src/web_app.py
```

浏览器打开 `http://localhost:8501`。

## 反馈收集与查询

每次回答完成后，页面底部会出现当前这条回答的「👍 有用 / 👎 没用」，可填写原因；提交后：

1. 写入 MySQL `feedback` 表；
2. 后端日志写一条 `FEEDBACK ...`；
3. 如果配置了企业微信机器人，会实时推送到群里。

### 实时查看

```bash
docker compose logs -f backend | grep FEEDBACK
# 或者看文件日志
tail -f logs/app.log | grep FEEDBACK
```

### 查询最近反馈

```bash
# 命令行（推荐）
docker compose exec backend python -m src.feedback_report --limit 20

# 或通过接口查询
curl -H "X-API-Key: $SERVICE_API_KEY" "http://127.0.0.1:8000/feedback?limit=20"
```

### 企业微信实时通知（可选）

在 `.env` 增加，然后重启 backend：

```
FEEDBACK_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=你的key
```

> 不配 webhook 也能用：反馈会正常落库并写日志，只是不会主动推送。详见 `docs/反馈功能说明.md`。

## 已知限制

- 只适配这一本手册，换 docx 要重跑 `ingestion`，清洗规则可能要调
- 依赖外部大模型，免费额度用尽会 403（代码已降级并记日志）
- 单机 Streamlit，几个人用没问题，几十人并发会卡
- 50 题评测偏小，判定用关键词匹配（存在假阳性）
- 已做 5-6 人定性测试（反馈良好，未系统记录）；未做 20-30 人大规模试用
- 反馈入口无登录，任何能打开页面的人都能提交（有接口限流，但无身份校验）；反馈区只针对当前最新一条回答，刷新页面后历史回答不再显示按钮
- Agent 超时返回 504 后，`asyncio.to_thread` 的工作线程无法真正取消，可能继续占用 CPU（后续改协作式超时/独立 worker）
- `/health` 只检查本地 MySQL 与向量库，不检查外部 Embedding/大模型额度（额度 403 时需要看后端日志）
- 评测目前只到"检索层"（命中/Hit@1/Hit@3），没有系统评测最终回答正确率
- `ingestion` 是全量重建，暂不支持增量更新/索引版本管理
- requirements 的 LangChain 系列使用版本区间；不同时间构建可能解析到不同小版本，复现部署建议 `pip freeze` 锁定

## 测试

```powershell
# 本机
python -m pytest tests -q

# Docker（compose 已把 ./tests 挂进 backend；否则容器里跑的是镜像内旧测试）
docker compose exec -T backend python -m pytest tests -q
```

当前预期：**28 passed**；覆盖 API 鉴权/限流/反馈、Agent 工具与降级、多轮查询改写、候选截断等。

## 部署

本地 Docker 四容器（MySQL + 后端 + 前端 + nginx）已跑通，本机通过 `http://localhost:8080` 访问（nginx 反代到 Streamlit）。

~~~powershell
# 构建并启动
docker compose up -d --build

# 初始化数据库表（首次）
docker compose exec backend python -m src.db

# 首次部署/换手册：建向量索引（需要 data/raw 里有 docx，且 DashScope 有 embedding 额度）
docker compose exec backend python -m src.ingestion

# 本机访问
# http://localhost:8080 （走 nginx）
# http://localhost:8501 （直连前端，调试用）
~~~

云服务器部署时设置环境变量 `NGINX_PORT=80`，只对外暴露 80 端口；公网只开放页面和 `/health`，数据库/后端/前端端口已绑定 127.0.0.1，`/ask`、`/agent`、`/feedback`、`/docs` 不暴露公网。

> 数据说明：手册为学校内部资料，仅用于本项目演示与学习，不对外分发原始 docx。

## 版本

V1 验证 → V2 重构 → V3 稳定性 → V4 数据层 → V6 已上线→ V7 用户反馈。详见 `版本变更记录.md`。
