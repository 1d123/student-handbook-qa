# 基础镜像：Python 3.10 精简版
FROM python:3.10-slim

# 容器工作目录
WORKDIR /app

# Python 不缓冲日志；pip 不缓存；HuggingFace 走国内镜像
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_ENDPOINT=https://hf-mirror.com

# 先拷依赖清单，利用 Docker 层缓存
COPY requirements.txt .

# 升级 pip（老版本解析器更容易报依赖冲突）
RUN pip install --upgrade pip -i https://pypi.tuna.tsinghua.edu.cn/simple

# 先装 CPU 版 torch（避免 CUDA 依赖，体积从数 GB 降到几百 MB）
# 本项目重排模型在 CPU 上跑，不需要 GPU
RUN pip install torch==2.14.0+cpu --index-url https://download.pytorch.org/whl/cpu

# 安装其余依赖（国内源）
RUN pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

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
