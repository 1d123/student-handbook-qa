# 日志配置：统一格式 + 同时输出控制台和文件。在入口处调一次setup_logging()即可




# python日志库
import logging
# 拿stdout
import sys
# 日志轮转：单个文件超过 10MB 就切新文件，最多保留 5 个
from logging.handlers import RotatingFileHandler
from src.config import LOG_DIR, LOG_FILE, LOG_LEVEL



def setup_logging():
    """初始化全局日志"""
    # 确保logs目录存在
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    # 拿到logger（所有模块的日志都会向上汇总到它）
    root = logging.getLogger()
    # 设置最低级别：低于这个级别的日志不输出
    root.setLevel(LOG_LEVEL)

    # root.handlers:装着所有输出口对象(如控制台/文件log)，默认是空列表
    if len(root.handlers) > 0:
        # 如果已经有handler
        # 就清空，避免重复打印
        root.handlers.clear()
    fmt = logging.Formatter(
        # 日志格式
        # astime:时间、levelname：级别、name：模块名、message：消息
        # -7s：级别名左对齐占7宽，让输出好看
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        # 时间格式
        datefmt="%Y-%m-%d %H:%M:%S"
    )
    # 控制台输出(stdout)
    # logging.StreamHandler:把日志记录写到一个流对象里（这里是sys.stdout）
    # sys.stdout:标准输出流
    # 意思就是通过sys.stdout把日志写到一个地方。因为uvicorn启动走的是stdout而应用日志不是
    console = logging.StreamHandler(sys.stdout)
    # 用上面的格式
    console.setFormatter(fmt)
    # 注册到根logger(把管子接到总日志器上)
    root.addHandler(console)

    # 文件输出：轮转模式，避免 app.log 无限增长撑爆磁盘
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    # 同一个格式
    file_handler.setFormatter(fmt)
    # 注册到根logger(把管子接到总日志器上)
    root.addHandler(file_handler)

    # 写一条启动日志
    root.info("日志系统初始化完成，日志文件：%s", LOG_FILE)