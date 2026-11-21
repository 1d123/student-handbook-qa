# -*- coding: utf-8 -*-
"""pytest 全局配置：在导入项目模块前设置环境变量，避免依赖本地 .env 与网络。"""

import os

# 测试用假 key（不会发出真实调用）
os.environ.setdefault("SERVICE_API_KEY", "test-service-key")
os.environ.setdefault("DASHSCOPE_API_KEY", "test-dashscope-key")
os.environ.setdefault("DB_PASSWORD", "test-password")
# 重排模型离线加载，避免联网
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("ENABLE_DOCS", "1")
