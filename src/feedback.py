# -*- coding: utf-8 -*-
"""反馈：落库 + 结构化日志 + 可选企业微信通知。"""

# 打印日志
import logging
# 后台线程：通知失败不阻塞用户请求
import threading

# 发企业微信 webhook
import requests

from src.config import FEEDBACK_WEBHOOK_URL
from src.db import list_feedback, save_feedback

# 本模块 logger
logger = logging.getLogger(__name__)


def _notify_wecom(rating, question, reason, session_id, mode):
    """发送企业微信机器人消息；只有配置了 FEEDBACK_WEBHOOK_URL 才会调用。"""
    # 没配 webhook 就直接返回，不影响主流程
    if not FEEDBACK_WEBHOOK_URL:
        return
    # 把 rating 转成人类可读文字
    if rating == 1:
        label = "👍 有用"
    else:
        label = "👎 没用"
    # 拼消息内容
    content = "【学生手册问答反馈】\n评价：" + label
    content += "\n模式：" + mode
    content += "\n问题：" + question[:200]
    if reason:
        content += "\n原因：" + reason[:300]
    if session_id:
        content += "\n会话：" + session_id
    payload = {"msgtype": "text", "text": {"content": content}}
    try:
        # 超时设置短一点，通知失败不能拖慢用户
        requests.post(FEEDBACK_WEBHOOK_URL, json=payload, timeout=3)
    except Exception as e:
        # 通知失败只记日志
        logger.warning("反馈通知发送失败: %s %s", type(e).__name__, str(e)[:200])


def record_feedback(session_id, mode, rating, reason, question, answer):
    """保存反馈、写结构化日志，并按需异步发送通知；返回数据库 id。"""
    # 先落库：失败会抛异常，由接口层返回 503
    row_id = save_feedback(session_id, mode, rating, reason, question, answer)
    # 结构化日志：方便 tail -f 实时看，也方便 grep
    logger.info(
        "FEEDBACK id=%s session=%s mode=%s rating=%s question=%s reason=%s",
        row_id,
        session_id,
        mode,
        rating,
        question[:100],
        reason[:100],
    )
    # 配了 webhook 才发通知；用后台线程避免阻塞请求
    if FEEDBACK_WEBHOOK_URL:
        thread = threading.Thread(
            target=_notify_wecom,
            args=(rating, question, reason, session_id, mode),
            daemon=True,
        )
        thread.start()
    return row_id


def fetch_feedback(limit=50):
    """查询最近反馈（给 GET /feedback 和命令行工具复用）。"""
    return list_feedback(limit)
