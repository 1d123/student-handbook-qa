# 检索 + 问答:jieba分词-混合检索-BGE重排-建链-流式回答



# 打印日志
import logging
# 本模块的logger
logger = logging.getLogger(__name__)
import os
import time
# 显式设置 CPU 线程数（服务器上默认可能只有 1 个线程，重排会慢十几倍）
os.environ.setdefault("OMP_NUM_THREADS", str(os.cpu_count() or 1))
os.environ.setdefault("MKL_NUM_THREADS", str(os.cpu_count() or 1))
# HuggingFace 国内镜像；必须在导入 sentence_transformers 之前设置
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
# 默认允许联网下载模型（别人 clone 后首次运行才能拉到重排模型）。
# 只有显式设置 HF_OFFLINE=1 时才强制离线（例如离线演示、CI 缓存齐全时）。
if os.getenv("HF_OFFLINE") == "1":
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
# 中文分词
import jieba
from langchain_community.document_loaders import TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import DashScopeEmbeddings
from langchain_chroma import Chroma
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import EnsembleRetriever
# 重排模型
import torch
from sentence_transformers import CrossEncoder
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
# 从config引入所有配置
from src.config import (
    CLEAN_TXT_PATH, CHROMA_DIR,
    EMBEDDING_MODEL, COLLECTION_NAME, CHUNK_SIZE,
    CHUNK_OVERLAP, CHUNK_SEPARATORS, BATCH_SIZE,
    RERANK_CANDIDATE_K, HYBRID_WEIGHTS, RERANK_MODEL, RERANK_TOP_K, CHAT_MODEL, get_api_key,
    DASHSCOPE_BASE_URL, THINKING_BUDGET, LLM_TIMEOUT, LLM_MAX_RETRIES
)

def jieba_tokenize(text):
    """
    :return:jieba分词，返回词列表
    """
    # 存切出来的词
    words = []
    # jieba.cut:精准模式分词，返回生成器
    for w in jieba.cut(text):
        # 逐个取词
        # 去掉空白
        w = w.strip()
        if w != "":
            # 如果不是空的
            words.append(w)
    return words

def split_handbook():
    """把清洗好的文本切成小块"""
    # 读清洗后的文本
    loader = TextLoader(str(CLEAN_TXT_PATH), encoding="utf-8")
    documents = loader.load()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=CHUNK_SEPARATORS
    )
    # 返回块列表
    return splitter.split_documents(documents)

def build_vector_retriever(k=RERANK_CANDIDATE_K):
    """创建向量检索器"""
    embedding_model = DashScopeEmbeddings(model=EMBEDDING_MODEL)
    vector_store = Chroma(
        collection_name=COLLECTION_NAME,
        embedding_function=embedding_model,
        persist_directory=str(CHROMA_DIR)
    )
    # 返回检索块
    return vector_store.as_retriever(search_kwargs={"k": k})

def build_bm25_retriever(chunks, k=RERANK_CANDIDATE_K):
    """创建BM25检索器"""
    # 用jieba分词建索引
    bm25 = BM25Retriever.from_documents(chunks, preprocess_func=jieba_tokenize)
    # 每次返回k块
    bm25.k = k
    # 返回检索器
    return bm25

def build_hybrid_retriever():
    """构建混合检索器"""
    # 切出文本块
    chunks = split_handbook()
    # bm25先多取，重排候选
    bm25 = build_bm25_retriever(chunks, RERANK_CANDIDATE_K)
    # 向量同bm25
    vector = build_vector_retriever(RERANK_CANDIDATE_K)
    hybrid = EnsembleRetriever(
        retrievers=[bm25, vector],
        weights=HYBRID_WEIGHTS
    )
    # 返回混合检索器
    return hybrid

def build_reranker():
    """加载重排模型"""
    model = CrossEncoder(RERANK_MODEL)
    # 设置 torch 线程数：默认可能只有 1，线程数=CPU 核数能快很多
    torch.set_num_threads(max(1, os.cpu_count() or 1))
    return model

def get_score(pair):
    """取元组中的分数"""
    # 内容：(文档, 分数) - 取分数
    return pair[1]

def rerank(question, docs, reranker):
    """用重排模型给候选块重新排序"""
    # 存（问题 + 资料）对
    pairs = []

    for d in docs:
        # 遍历候选块
        # 组成一对
        pairs.append([question, d.page_content])
    # 打分
    scores = reranker.predict(pairs)
    # 按分数从高到低排序
    ranked = sorted(zip(docs, scores), key=get_score, reverse=True)
    # 存结果
    top = []
    for doc, score in ranked[: RERANK_TOP_K]:
        # 取前RERANK_TOP_K块
        top.append(doc)
    # 返回重排后的块
    return top
# 缓存：混合检索只建1次
_hybrid_retriever = None
# 缓存：重排模型只加载1次
_reranker = None
# 缓存：问答链只建1次
_chain = None

def get_hybrid_retriever():
    """拿到混合检索器"""
    # 声明修改模块变量
    global _hybrid_retriever
    if _hybrid_retriever is None:
        # 第一次为空
        # 构建并缓存
        _hybrid_retriever = build_hybrid_retriever()
    return _hybrid_retriever

def get_reranker():
    """拿到重排模型"""
    # 声明修改模块变量
    global _reranker
    if _reranker is None:
        # 第一次为空
        # 加载并缓存
        _reranker = build_reranker()
    return _reranker

def search(question):
    """完整检索（混合检索 + 重排）拿到前3块"""
    # 拿到混合检索器
    hybrid = get_hybrid_retriever()
    # 拿到候选块
    # 注意：EnsembleRetriever 返回的是两路结果的去重并集（最多 12 块），
    # 这里截断到 RERANK_CANDIDATE_K，保证线上重排块数与评测口径一致。
    candidates = hybrid.invoke(question)[:RERANK_CANDIDATE_K]
    # 拿到重排模型
    reranker = get_reranker()
    # 返回前3块
    return rerank(question, candidates, reranker)

# 健康检查用的 Chroma 客户端与结果缓存（避免每次 /health 都新建客户端）
_vector_client = None
_vector_health_ts = 0.0
_vector_health_ok = False


def check_vector_store(ttl=10):
    """检查向量库是否可用且非空（复用客户端，结果缓存 ttl 秒）。"""
    global _vector_client, _vector_health_ts, _vector_health_ok
    now = time.time()
    if now - _vector_health_ts < ttl:
        return _vector_health_ok
    try:
        if _vector_client is None:
            import chromadb
            _vector_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        collection = _vector_client.get_collection(COLLECTION_NAME)
        ok = collection.count() > 0
    except Exception as e:
        logger.warning("向量库健康检查失败: %s %s", type(e).__name__, str(e)[:200])
        ok = False
    _vector_health_ts = now
    _vector_health_ok = ok
    return ok


def build_model():
    """创建对话模型"""
    model = ChatOpenAI(
        model=CHAT_MODEL,
        api_key=get_api_key(),
        base_url=DASHSCOPE_BASE_URL,
        # 限制思考深度
        extra_body={"thinking_budget": THINKING_BUDGET},
        # 单次请求超时秒数
        # requests/httpx客户端层，超时抛异常
        timeout=LLM_TIMEOUT,
        # 失败后自动重试次数
        # openai客户端内置重试，网络错误、429限流、5xx
        # 401不生效
        max_retries=LLM_MAX_RETRIES
    )
    return model

def build_prompt():
    """创建提示词模板"""
    return ChatPromptTemplate.from_messages([
        ("system", (
            "仅根据下面的参考资料回答学生手册问题，遵守以下规则：\n"
            "1) 资料里找不到答案：回答「手册中未找到相关条例」，不要编造；\n"
            "2) 与手册无关的问题（闲聊、其他学校、其他年份、时政等）：回答「此问题不在回答范围内」；\n"
            "3) 回答尽量标注依据片段编号，例如【片段1】。\n"
            "参考资料：\n{context}"
        )),
        ("human", "{question}")
    ])

def format_docs(docs):
    """把文档拼成一段文字，并标注片段编号，便于回答引用依据。"""
    parts = []
    for i, doc in enumerate(docs, 1):
        # 给每块加编号：模型回答时可以引用【片段N】
        parts.append("【片段" + str(i) + "】\n" + doc.page_content)
    return "\n\n".join(parts)

def build_chain():
    """组装链"""
    chain = build_prompt() | build_model() | StrOutputParser()
    return chain

def get_chain():
    """拿到链（只建一次）"""
    # 声明修改模块变量
    global _chain
    if _chain is None:
        # 第一次为空
        # 构建并缓存
        _chain = build_chain()
    return _chain

# 多轮对话里"明显指代/省略"的标记（多字词，避免误伤"这学期""还有哪些"）
_ANAPHORA_PHRASES = (
    "这个", "那个", "它", "该条", "此条", "上述", "前面", "刚才",
    "上面说的", "之前说的", "那这个", "那它",
)
# 极短追问（如"扣几分？""要多久？"）才认为省略了主语
_SHORT_QUESTION_MAX = 5
# 明确省略式追问
_ELLIPSIS_FOLLOWUPS = ("还有呢", "还有吗", "那呢", "这呢", "然后呢")


def build_retrieval_query(question, history_text=""):
    """多轮检索查询改写（规则版）。

    只在"明显指代/省略"时补上一轮用户问题，避免把完整短问题带偏：
    - 含"这个/那个/它/该条/上述/前面"等指代词；
    - 或问题极短（<=5 字，如"扣几分？"）；
    - 或本身就是省略式追问（"还有呢""那呢"）。

    像"旷课多少学时会被开除""转专业要走哪些流程"这类完整问题不改写。

    :param question: 当前用户问题
    :param history_text: 前端拼好的历史文本（形如"用户：...\n助手：..."）
    :return: 用于检索的 query
    """
    q = question.strip()
    if not history_text:
        return q
    last_user = ""
    for line in history_text.splitlines():
        line = line.strip()
        if line.startswith("用户：") or line.startswith("用户:"):
            last_user = line.split("：", 1)[-1] if "：" in line else line.split(":", 1)[-1]
    if not last_user:
        return q

    need_context = False
    if any(word in q for word in _ANAPHORA_PHRASES):
        need_context = True
    elif q in _ELLIPSIS_FOLLOWUPS:
        need_context = True
    elif len(q) <= _SHORT_QUESTION_MAX:
        need_context = True

    if need_context:
        return last_user.strip() + " " + q
    return q


def answer_stream(question, history_text=""):
    """
    流式回答
    :param question: 用户问题
    :param history_text: 历史对话文字
    """
    # 先做多轮查询改写，再检索
    retrieval_query = build_retrieval_query(question, history_text)
    docs = search(retrieval_query)
    # 拼资料
    context = format_docs(docs)
    # 默认原问题
    full_question = question
    if history_text != "":
        # 历史与当前问题之间加明确分隔，避免被拼成一句话
        full_question = history_text.rstrip() + "\n当前问题：" + question
    chain = get_chain()
    for piece in chain.stream({
        "context": context,
        "question": full_question
    }):
        # 一块一块吐出来
        yield piece

# 兜底：出错时直接返回这句，不让接口报500
DEGRADE_MESSAGE = "系统繁忙，请稍后重试。若反复失败，可换个问法"
def answer_stream_safe(question, history_text=""):
    """
    带兜底的流式回答
    :param question: 用户问题
    :param history_text: 历史对话，默认为空
    """
    try:
        for piece in answer_stream(question, history_text):
            yield piece
    except Exception as e:
        # 出现异常（模型超时/网络错误/检索失败等）
        # 日志：异常类型+前200字
        # logger.exception 会带完整堆栈，便于定位真实错误
        logger.exception("流式回答失败: %s %s", type(e).__name__, str(e)[:200])
        # 降级返回友好提示
        yield DEGRADE_MESSAGE

if __name__ == '__main__':
    # 测试一下：
    question = "旷课怎么处罚？"
    docs = search(question)
    for piece in answer_stream(question):
        print(piece, end="", flush=True)

