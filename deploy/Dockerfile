# 基础镜像：Python 3.10（Debian 基础系统）
# 注意：不同环境/镜像源解析到的基础系统可能是 Debian 11/12/13，下面会自动兼容
FROM python:3.10

# 修复部分 Debian 11 镜像自带 sqlite3 过旧（chromadb 要求 >=3.35）
# 如果基础系统已经是 Debian 12/13（sqlite >=3.40），这一步会自动跳过
RUN python -c "import sqlite3,sys; sys.exit(0 if sqlite3.sqlite_version_info >= (3,35,0) else 1)" \
    || (mv /etc/apt/sources.list /etc/apt/sources.list.bak \
        && echo "deb [trusted=yes] http://mirrors.cloud.aliyuncs.com/debian bookworm main" > /etc/apt/sources.list.d/bookworm.list \
        && apt-get -o Acquire::http::Timeout=15 -o Acquire::http::Retries=2 update \
        && apt-get install -y --no-install-recommends --allow-unauthenticated -t bookworm libsqlite3-0 \
        && mv /etc/apt/sources.list.bak /etc/apt/sources.list \
        && rm -f /etc/apt/sources.list.d/bookworm.list \
        && rm -rf /var/lib/apt/lists/*)

# 容器工作目录
WORKDIR /app

# Python 不缓冲日志；pip 不缓存；HuggingFace 走国内镜像
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_ENDPOINT=https://hf-mirror.com

# 先拷依赖清单，利用 Docker 层缓存
COPY requirements.txt .

# 升级 pip（老版本解析器更容易报依赖冲突）
RUN pip install --upgrade pip -i http://mirrors.cloud.aliyuncs.com/pypi/simple --trusted-host mirrors.cloud.aliyuncs.com

# 先装 CPU 版 torch（避免 CUDA 依赖，体积从数 GB 降到几百 MB）
# 本项目重排模型在 CPU 上跑，不需要 GPU
RUN pip install torch==2.14.0+cpu --index-url https://download.pytorch.org/whl/cpu --extra-index-url http://mirrors.cloud.aliyuncs.com/pypi/simple/ --trusted-host mirrors.cloud.aliyuncs.com

# 安装其余依赖（国内源）
RUN pip install -r requirements.txt -i http://mirrors.cloud.aliyuncs.com/pypi/simple --trusted-host mirrors.cloud.aliyuncs.com

# 拷贝源码（data 不拷入镜像，运行时挂载）
COPY src ./src
COPY tests ./tests

# 服务端口
EXPOSE 8000

# 容器健康检查：检查 8000 端口是否可连接（存活检查）
# 业务就绪状态用 /health 接口查看（它会检查数据库与向量库）
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import socket; s=socket.create_connection(('127.0.0.1',8000),3); s.close()" || exit 1

# 启动命令
CMD ["python", "-m", "uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
