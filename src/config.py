# 此文件为全局配置项（唯一配置源）




# Path：路径对象
from pathlib import Path

# os:读环境变量
import os

# load_dotenv:把.env里的变量加载成环境变量
from dotenv import load_dotenv




# 项目根目录：从本文件开始，往上是src再往上是根目录
# __file__:本文件路径，.resolve():转成绝对路径, .parent两次（src-根目录）
BASE_DIR= Path(__file__).resolve().parent.parent

# 读.env里的密钥
load_dotenv()




# ----------数据路径

# 数据总目录
DATA_DIR = BASE_DIR / "data"

# 手册数据docx目录
RAW_DIR = DATA_DIR / "raw"
# 手册文件路径
DOCX_PATH = RAW_DIR / "广州铁路职业技术学院学生手册2024版.docx"

# 清洗后的数据文本目录
PROCESSED_DIR = DATA_DIR / "processed"
# 清洗后的文本文件路径
CLEAN_TXT_PATH = PROCESSED_DIR / "handbook_clean.txt"

# 评测集目录
EVAL_DIR = DATA_DIR / "eval"
# 50题测试集路径
EVAL_PATH = EVAL_DIR / "questions_v2.json"

# 向量库目录
CHROMA_DIR = DATA_DIR / "chroma"





# ----------模型配置
# 聊天模型：支持环境变量覆盖，换模型不用改代码
CHAT_MODEL = os.getenv("CHAT_MODEL", "qwen4-max")
# 向量模型
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "qwen3.7-text-embedding-flash")

# 重排模型：本地 sentence-transformers 加载
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-base")

# 百炼的OpenAI兼容接口地址
DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"

# 限制思考深度（越大越慢，512是平衡点）
THINKING_BUDGET = 512




# ----------切分参数
# 每块最多500字
CHUNK_SIZE = 500

# 相邻块重叠50字
CHUNK_OVERLAP = 50

# 切分优先级
CHUNK_SEPARATORS = ["\n\n", "\n", "，", "。", "？", "！", ",", ".", "?", "!"]




# ----------检索参数
# 向量库集合名
COLLECTION_NAME = "handbook"

# 向量检索取5块
VECTOR_K = 5

# BM25检索取5块
BM25_K = 5

# 混合检索权重：bm25占0.3、向量占0.7
HYBRID_WEIGHTS = [0.3, 0.7]

# 重排前先各取6块（候选）
# 线上 2 核服务器实测：10 块重排约 25 秒，6 块约 13 秒；质量基本不变
RERANK_CANDIDATE_K = 6

# 重排后只喂前3块给模型
RERANK_TOP_K = 3

# 向量库写入批次（服务端单次上限20）
BATCH_SIZE = 20




# ----------接口配置
# 本地开发绑定地址
API_HOST = "127.0.0.1"

# 后端端口
API_PORT = 8000

# 后端接口地址：本地默认127.0.0.1，容器里用环境变量覆盖成http://backend:8000
API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")




# 单次大模型调用超时30秒就抛异常，避免无限等待
LLM_TIMEOUT = 30

# 失败自动重试次数(只对网络异常429有效，认证错误不会重试)
# 2:总共最多尝试3次
LLM_MAX_RETRIES = 2

# Agent整体超时(秒)
# 超过60秒直接降级
AGENT_TIMEOUT = 60

# Agent最多走几步(防止反复调用工具打转)
# 正常调一次工具+回答共4步
AGENT_RECURSION_LIMIT = 6

# 健康检查超时（秒）
HEALTH_CHECK_TIMEOUT = int(os.getenv("HEALTH_CHECK_TIMEOUT", "5"))
# 每个客户端每分钟最多请求数（0=关闭限流）
RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", "30"))
# 是否开放 /docs（生产建议关，本地开发默认开）
ENABLE_DOCS = os.getenv("ENABLE_DOCS", "1") == "1"





# 日志目录
LOG_DIR = BASE_DIR / "logs"
# 日志文件路径
LOG_FILE = LOG_DIR / "app.log"
# 日志级别：DEBUG/INFO/WARNING/ERROR/CRITICAL
# INFO:记录正常流程；DEBUG：调试时详细，生产不开
LOG_LEVEL = "INFO"



# 数据库主机：从.env读，读不到就默认本机
DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
# 端口：.env里是字符串，这里转成int
DB_PORT = int(os.getenv("DB_PORT", "3306"))
# 用户名
DB_USER = os.getenv("DB_USER", "root")
# 密码
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
# 库名
DB_NAME = os.getenv("DB_NAME", "handbook_qa")
# 连接超时（秒）：连不上时尽快失败，不无限等
DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "5"))
# 读写超时（秒）
DB_READ_TIMEOUT = int(os.getenv("DB_READ_TIMEOUT", "30"))
# 单个会话最多读取最近多少条消息（防止历史无限增长拖慢页面）
MEMORY_MAX_MESSAGES = int(os.getenv("MEMORY_MAX_MESSAGES", "500"))
# 索引元数据文件（记录本次建库的块数、来源文件、时间）
INDEX_META_PATH = PROCESSED_DIR / "index_meta.json"

# 反馈通知：企业微信群机器人 webhook（可选；不填则只写库和日志）
FEEDBACK_WEBHOOK_URL = os.getenv("FEEDBACK_WEBHOOK_URL", "").strip()

def get_db_config():
    """校验并返回数据库配置字典"""
    if DB_PASSWORD is None or DB_PASSWORD.strip() == "":
        # 密码没配置好
        raise RuntimeError("未找到DB_PASSWORD，请在.env配置")
    return {
        # 主机
        "host": DB_HOST,
        # 端口
        "port": DB_PORT,
        # 用户名
        "user": DB_USER,
        # 密码
        "password": DB_PASSWORD,
        # 库名
        "database": DB_NAME
    }


# ----------工具函数
def get_api_key():
    """读取并校验API KEY"""
    # 从环境变量取值
    key = os.getenv("DASHSCOPE_API_KEY")
    if key is None or key.strip() == "":
        # 直接报错并提示
        raise RuntimeError("未找到KEY,请检查.env文件")
    # 找到了就返回正确的key
    return key

# 接口鉴权
def get_service_api_key():
    """
    读取接口鉴权用的key
    :return: 返回key
    """
    # 从环境变量读.env
    # 此getnev变量和environ不用，这个当变量不存在时返回None，而environ直接报错
    key = os.getenv("SERVICE_API_KEY")
    if key is None or key.strip() == "":
        # 没配置就报错
        # raise：主动抛出异常；RuntimeError：异常类型（缺配置、依赖没装好）；括号内为报错信息
        raise RuntimeError("未找到鉴权key，请在.env配置")
    return key

if __name__ == "__main__":
    # 直接运行本文件时做自检：python -m src.config
    print("项目根目录:", BASE_DIR)
    print("手册文件:", DOCX_PATH.exists(), DOCX_PATH)
    print("测试集文件:", EVAL_PATH.exists(), EVAL_PATH)
    print("API Key 长度:", len(get_api_key()))