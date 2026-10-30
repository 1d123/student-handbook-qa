# 接口层：POST / ask 流式回答   ；  GET / health 健康检查



# 本模块打日志用
import logging
# 算请求耗时
import time
# 在中间件里拿请求信息
from fastapi import Request
# 日志初始化函数
from src.logging_conf import setup_logging
# 导入时初始化日志(需在logger前)
setup_logging()
# 本模块的logger，__name__会是src.api.main
logger = logging.getLogger(__name__)
# 异步工具，用于给agent调用加超时上限
import asyncio
# web框架，自动生成接口文档
# Depends:依赖注入(把校验函数挂到路由上)
# HTTPException:抛HTTP错误
from fastapi import FastAPI, Depends, HTTPException
# 流式回答
from fastapi.responses import StreamingResponse
# 声明用请求头传key，/docs会出现Authorize按钮
from fastapi.security import APIKeyHeader
# BaseModel:定义请求体的数据结构， Field：给字段加约束
from pydantic import BaseModel, Field
from src.retrieval import answer_stream_safe
from src.agent import ask_agent
from src.config import API_HOST, API_PORT, get_service_api_key, AGENT_TIMEOUT



class AskRequest(BaseModel):
    # 请求体结构（FastAPI会自动校验，不合规返回422）
    question: str = Field(
        # 表示必填
        ...,
        min_length=1,
        max_length=500
    )
    history: str = Field(
        # 表示可选，默认空字符串，不写“”也行
        "",
        max_length=2000
    )

# 创建FastAPI应用对象
app = FastAPI(
    title="学生手册问答API",
    version="V1"
)

# 注册HTTP中间件：每个请求都会经过它
@app.middleware("http")
async def log_requests(request: Request, call_next):
    """
    :param request:进来的请求对象
    :param call_next: 调用真正的接口处理函数
    """
    # 开始计时
    t0 = time.perf_counter()
    # 执行后续处理(接口本身)
    response = await call_next(request)
    # 耗时换算成毫秒
    cost_ms = (time.perf_counter() - t0) * 1000
    logger.info(
        "请求%s %s - %s, 耗时%.0fms",
        # 方法（GET/POST）
        request.method,
        # 路径(/ask、/agent、/health)
        request.url.path,
        # 响应状态码
        response.status_code,
        # 耗时
        cost_ms
    )
    # 把响应返回客户端
    return response


api_key_header = APIKeyHeader(
    # 声明请求头名字
    name="X-API-key",
    # 缺少时不自动报错，交给下面的函数统一处理(返回401)
    auto_error=False
)

def verify_api_key(key: str = Depends(api_key_header)):
    """受保护接口执行前先调用此函数"""
    if key is None or key != get_service_api_key():
        # 没带key或key不对
        raise HTTPException(
            # 401=未认证
            status_code=401,
            # 错误信息
            detail = "无效或缺失的key"
        )
    # 校验通过什么也不做，请求继续。但错了就报错

@app.on_event("startup")
# 应用启动时执行一次
def prewarm():
    # 定义函数：预热检索器、重排模型、问答链
    from src.retrieval import get_hybrid_retriever, get_reranker, get_chain
    # 局部导入，避免循环依赖
    logger.info("预热中（建检索器 + 加载重排模型）...")
    # 日志
    try:
        # try：预热失败也不让服务退出
        get_hybrid_retriever()
        # 建检索器（含 Chroma 客户端）
        get_reranker()
        # 加载重排模型
        get_chain()
        # 建问答链
        logger.info("预热完成")
        # 成功日志
    except Exception as e:
        # 预热失败（Key 缺失/模型加载失败等）
        logger.error("预热失败，服务将以降级模式运行: %s %s", type(e).__name__, str(e)[:200])
        # 记录原因，但继续启动

# 注册get / health 路由
@app.get("/health")
def health():
    """健康检查函数"""
    return {"status": "ok"}

# 注册post / ask 路由
# 鉴权dependencies:访问该接口前先执行检查函数
@app.post("/ask", dependencies=[Depends(verify_api_key)])
def ask(body: AskRequest):
    """请求体会被自动解析成AskRequest对象"""
    def gen():
        """生成器函数：把答案一块一块扔出去"""
        for piece in answer_stream_safe(body.question, body.history):
            # 调检索层，流式拿答案
            yield piece
    return StreamingResponse(
        gen(),
        # 纯文本
        media_type="text/plain; charset=utf-8"
    )

# 鉴权dependencies:访问该接口前先执行检查函数
@app.post("/agent", dependencies=[Depends(verify_api_key)])
# 注册路由（带鉴权）
async def agent_ask(body: AskRequest):
    # async def：改成异步函数，才能用 asyncio.wait_for 加超时
    try:
        answer, used = await asyncio.wait_for(
            # wait_for：给一个任务设"最长等待时间"，超时就抛 TimeoutError
            asyncio.to_thread(ask_agent, body.question),
            # to_thread：把同步阻塞函数丢到线程池执行，不卡住事件循环
            #   参数1：要执行的函数；参数2：传给该函数的第一个参数
            timeout=AGENT_TIMEOUT,
            # timeout（秒）：超过这个时间就放弃等待
            #   不加会怎样：Agent 打转时请求一直挂着（之前 180 秒超时就是这样）
        )
        # 正常完成
        return {
            "answer": answer,
            # 答案
            "tools_used": used,
            # 用过的工具
            "degraded": False,
            # 是否降级（False = 正常）
        }
        # 返回
    except asyncio.TimeoutError:
        # Agent 超过 AGENT_TIMEOUT 还没结束
        return {
            "answer": "（Agent 响应超时，请改用普通模式或稍后重试）",
            # 友好提示
            "tools_used": [],
            # 未完成，工具列表为空
            "degraded": True,
            # 标记为降级
        }

if __name__ == '__main__':
    # 测试
    # uvicorn:ASGI服务器
    import uvicorn
    # 启动服务
    uvicorn.run("src.api.main:app", host=API_HOST, port=API_PORT)