# -*- coding: utf-8 -*-
"""接口层：GET /health；POST /ask（流式）；POST /agent；POST/GET /feedback。"""

import asyncio
import hmac
import logging
import time
import uuid
# Literal：限制评价只能是 1（有用）或 -1（没用）
from typing import Literal
from collections import OrderedDict, deque
# 生命周期管理器：替代已弃用的 on_event("startup")
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from src.config import (
    API_HOST,
    API_PORT,
    AGENT_TIMEOUT,
    ENABLE_DOCS,
    RATE_LIMIT_PER_MINUTE,
    get_service_api_key,
)
from src.logging_conf import setup_logging

# 导入时初始化日志（需在 logger 之前）
setup_logging()
logger = logging.getLogger(__name__)

from src.agent import ask_agent
from src.db import check_db, init_feedback_table
from src.feedback import fetch_feedback, record_feedback
from src.retrieval import answer_stream_safe, check_vector_store


class AskRequest(BaseModel):
    """问答请求体结构。"""

    # 必填，1-500 字
    question: str = Field(..., min_length=1, max_length=500)
    # 可选历史（前端拼好的最近几轮），限制长度防止超大请求
    history: str = Field("", max_length=4000)


class FeedbackRequest(BaseModel):
    """用户反馈请求体。"""

    # 会话 id，便于把反馈和对话关联起来
    session_id: str = Field("", max_length=32)
    # 回答模式：normal / agent
    mode: str = Field("normal", max_length=16)
    # 1=有用，-1=没用（Literal 会自动拒绝 0 和其他值）
    rating: Literal[-1, 1]
    # 选填原因，最多 500 字
    reason: str = Field("", max_length=500)
    # 用户问题，最多 500 字
    question: str = Field(..., min_length=1, max_length=500)
    # 回答内容，最多 5000 字（超长由前端截断）
    answer: str = Field("", max_length=5000)


def _prewarm():
    """启动预热：建检索器 + 加载重排模型；失败只记日志，服务降级启动。"""
    from src.retrieval import get_hybrid_retriever, get_reranker, get_chain

    logger.info("预热中（建检索器 + 加载重排模型）...")
    try:
        get_hybrid_retriever()
        get_reranker()
        get_chain()
        logger.info("预热完成")
    except Exception as e:
        logger.error("预热失败，服务将以降级模式运行: %s %s", type(e).__name__, str(e)[:200])


@asynccontextmanager
async def lifespan(app):
    """应用生命周期：启动时预热，关闭时无需额外清理。"""
    # 兜底建反馈表；数据库暂时不可用也不影响问答启动
    try:
        init_feedback_table()
    except Exception as e:
        logger.warning("反馈表初始化失败（不影响问答）: %s %s", type(e).__name__, str(e)[:200])
    _prewarm()
    yield


# 创建 FastAPI 应用；生产可关掉 /docs 避免暴露接口结构
app = FastAPI(
    title="学生手册问答API",
    version="V7",
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
    lifespan=lifespan,
)

# 简易内存限流：client -> 最近 60 秒内的时间戳队列
# 已知限制（面试可主动讲）：
#   1) 单进程内存版，多进程/多实例不共享（生产可换 Redis）
#   2) key 优先用客户端可控的 X-Session-ID，换 id 可换桶（只绑 127.0.0.1，风险低）
#   3) 用 OrderedDict 限制 key 数量，防止随机 id 把内存撑爆
_MAX_RATE_KEYS = 5000
_rate_window = OrderedDict()


def _client_key(request: Request):
    """限流用的客户端标识：优先会话 id，其次 X-Forwarded-For，最后连接 IP。

    为什么不能只用 request.client.host：服务在 nginx / 前端容器后面时，
    所有用户看到的都是同一个代理 IP，会把全局限流成一个桶。
    """
    session_id = request.headers.get("X-Session-ID")
    if session_id:
        return "sid:" + session_id
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        # 取第一个（最靠近用户的）IP
        return "ip:" + forwarded.split(",")[0].strip()
    return "ip:" + (request.client.host if request.client else "unknown")


def check_rate_limit(client_id):
    """每个客户端每分钟最多 N 次（N=0 时关闭限流）。"""
    if RATE_LIMIT_PER_MINUTE <= 0:
        return
    now = time.time()
    # pop 再放回，相当于把该 key 移到 LRU 队尾
    q = _rate_window.pop(client_id, None)
    if q is None:
        q = deque()
    while q and q[0] < now - 60:
        q.popleft()
    if len(q) >= RATE_LIMIT_PER_MINUTE:
        _rate_window[client_id] = q
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后重试")
    q.append(now)
    _rate_window[client_id] = q
    # key 数量超上限时丢掉最旧的 1/4，避免无限增长
    if len(_rate_window) > _MAX_RATE_KEYS:
        for _ in range(max(1, len(_rate_window) // 4)):
            _rate_window.popitem(last=False)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """请求日志：记录 request_id、方法、路径、状态码、耗时；异常也记录。"""
    request_id = uuid.uuid4().hex[:12]
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as e:
        cost_ms = (time.perf_counter() - t0) * 1000
        logger.exception(
            "request_id=%s %s %s 异常 - %s, 耗时%.0fms",
            request_id,
            request.method,
            request.url.path,
            type(e).__name__,
            cost_ms,
        )
        raise
    cost_ms = (time.perf_counter() - t0) * 1000
    logger.info(
        "request_id=%s %s %s - %s, 耗时%.0fms",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        cost_ms,
    )
    response.headers["X-Request-ID"] = request_id
    return response


api_key_header = APIKeyHeader(
    # 统一用 X-API-Key（HTTP 头不区分大小写，但代码与文档保持一致）
    name="X-API-Key",
    auto_error=False,
)


def verify_api_key(request: Request, key: str = Depends(api_key_header)):
    """受保护接口的鉴权 + 限流。"""
    expected = get_service_api_key()
    # 常量时间比较，避免逐字符比较带来的时序信息
    if key is None or not hmac.compare_digest(key, expected):
        raise HTTPException(status_code=401, detail="无效或缺失的 key")
    check_rate_limit(_client_key(request))


@app.get("/health")
def health():
    """健康检查：数据库 + 向量库，任一不可用返回 503。"""
    db_ok = check_db()
    vector_ok = check_vector_store()
    ok = db_ok and vector_ok
    return JSONResponse(
        status_code=200 if ok else 503,
        content={
            "status": "ok" if ok else "degraded",
            "db": db_ok,
            "vector_store": vector_ok,
        },
    )


@app.post("/ask", dependencies=[Depends(verify_api_key)])
def ask(body: AskRequest):
    """普通 RAG 流式问答。"""

    def gen():
        for piece in answer_stream_safe(body.question, body.history):
            yield piece

    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8")


@app.post("/feedback", dependencies=[Depends(verify_api_key)])
def submit_feedback(body: FeedbackRequest):
    """保存用户反馈：写 MySQL + 写日志 + 可选企业微信通知。"""
    try:
        row_id = record_feedback(
            session_id=body.session_id,
            mode=body.mode,
            rating=body.rating,
            reason=body.reason,
            question=body.question,
            answer=body.answer,
        )
    except Exception:
        # 打印完整堆栈，方便排查数据库/建表问题
        logger.exception("反馈保存失败")
        raise HTTPException(status_code=503, detail="反馈保存失败，请稍后重试")
    return {"ok": True, "id": row_id}


@app.get("/feedback", dependencies=[Depends(verify_api_key)])
def get_feedback(limit: int = 50):
    """查询最近反馈（需要 X-API-Key）。"""
    # 限制查询条数，防止一次拉太多
    if limit < 1:
        limit = 1
    if limit > 200:
        limit = 200
    try:
        items = fetch_feedback(limit)
    except Exception:
        logger.exception("反馈查询失败")
        raise HTTPException(status_code=503, detail="查询反馈失败，请稍后重试")
    return {"count": len(items), "items": items}


@app.post("/agent", dependencies=[Depends(verify_api_key)])
async def agent_ask(body: AskRequest):
    """Agent 问答：有超时上限，失败/超时返回明确状态码。"""
    try:
        answer, used = await asyncio.wait_for(
            asyncio.to_thread(ask_agent, body.question, body.history),
            timeout=AGENT_TIMEOUT,
        )
        return {"answer": answer, "tools_used": used, "degraded": False}
    except asyncio.TimeoutError:
        logger.warning("Agent 超时（%s 秒）", AGENT_TIMEOUT)
        return JSONResponse(
            status_code=504,
            content={
                "answer": "（Agent 响应超时，请改用普通模式或稍后重试）",
                "tools_used": [],
                "degraded": True,
            },
        )
    except Exception as e:
        logger.exception("Agent 接口异常: %s %s", type(e).__name__, str(e)[:300])
        return JSONResponse(
            status_code=503,
            content={
                "answer": "服务暂时不可用，请稍后重试",
                "tools_used": [],
                "degraded": True,
            },
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("src.api.main:app", host=API_HOST, port=API_PORT)
