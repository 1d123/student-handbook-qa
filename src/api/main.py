# 接口层：POST / ask 流式回答   ；  GET / health 健康检查




# web框架，自动生成接口文档
from fastapi import FastAPI
# 流式回答
from fastapi.responses import StreamingResponse
# BaseModel:定义请求体的数据结构， Field：给字段加约束
from pydantic import BaseModel, Field
from src.retrieval import answer_stream
from src.agent import ask_agent
from src.config import API_HOST, API_PORT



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

@app.on_event("startup")
# 应用启动时执行一次（在主线程，不在请求线程里）
def prewarm():
    # 定义函数：预热检索器、重排模型、问答链
    from src.retrieval import get_hybrid_retriever, get_reranker, get_chain
    # 这里导入，避免循环依赖
    print("[startup] 预热中（建检索器 + 加载重排模型）...")
    # 日志
    get_hybrid_retriever()
    # 在主线程里创建 Chroma 客户端和 BM25 索引（关键）
    get_reranker()
    # 在主线程里加载 BGE 重排模型
    get_chain()
    # 在主线程里创建大模型对象和链
    print("[startup] 预热完成")
    # 日志

# 注册get / health 路由
@app.get("/health")
def health():
    """健康检查函数"""
    return {"status": "ok"}

# 注册post / ask 路由
@app.post("/ask")
def ask(body: AskRequest):
    """请求体会被自动解析成AskRequest对象"""
    def gen():
        """生成器函数：把答案一块一块扔出去"""
        for piece in answer_stream(body.question, body.history):
            # 调检索层，流式拿答案
            yield piece
    return StreamingResponse(
        gen(),
        # 纯文本
        media_type="text/plain; charset=utf-8"
    )

@app.post("/agent")
def agent_ask(body: AskRequest):
    answer, used = ask_agent(body.question)
    return {
        "answer": answer,
        "tools_used": used
    }

if __name__ == '__main__':
    # 测试
    # uvicorn:ASGI服务器
    import uvicorn
    # 启动服务
    uvicorn.run("src.api.main:app", host=API_HOST, port=API_PORT)