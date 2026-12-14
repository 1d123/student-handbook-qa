# -*- coding: utf-8 -*-
"""MySQL 连接层：连接、游标上下文、建表、健康检查。"""

# 打印日志
import logging
# 上下文管理器：with db_cursor() as cur
from contextlib import contextmanager

# MySQL 驱动
import pymysql

from src.config import (
    DB_NAME,
    DB_CONNECT_TIMEOUT,
    DB_READ_TIMEOUT,
    get_db_config,
)

# 本模块 logger
logger = logging.getLogger(__name__)

# 反馈表建表语句：可重复执行，rating=1 表示有用，rating=-1 表示没用
FEEDBACK_DDL = """
    CREATE TABLE IF NOT EXISTS feedback (
        id BIGINT AUTO_INCREMENT PRIMARY KEY,
        session_id VARCHAR(32) NOT NULL DEFAULT '',
        mode VARCHAR(16) NOT NULL DEFAULT 'normal',
        rating TINYINT NOT NULL,
        reason VARCHAR(500) NOT NULL DEFAULT '',
        question VARCHAR(500) NOT NULL,
        answer MEDIUMTEXT NOT NULL,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_feedback_created (created_at)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def get_connection():
    """创建一个 MySQL 连接（调用方负责 close）。"""
    cfg = get_db_config()
    return pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset="utf8mb4",
        # 手动提交：需要事务时显式 commit/rollback
        autocommit=False,
        cursorclass=pymysql.cursors.DictCursor,
        # 超时：连不上/读太慢时尽快失败，不挂死请求
        connect_timeout=DB_CONNECT_TIMEOUT,
        read_timeout=DB_READ_TIMEOUT,
        write_timeout=DB_READ_TIMEOUT,
    )


@contextmanager
def db_cursor(commit=False):
    """游标上下文：自动 commit/rollback/close，避免连接泄漏。"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            yield cur
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_tables():
    """创建项目需要的两张表（可重复执行）。"""
    with db_cursor(commit=True) as cur:
        # 会话表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                session_id VARCHAR(32) NOT NULL UNIQUE,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        # 消息表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS chat_messages (
                id BIGINT AUTO_INCREMENT PRIMARY KEY,
                session_id VARCHAR(32) NOT NULL,
                role VARCHAR(16) NOT NULL,
                content MEDIUMTEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_session (session_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """)
        # 反馈表
        cur.execute(FEEDBACK_DDL)
    print("建表完成：chat_sessions / chat_messages / feedback")


def init_feedback_table():
    """单独创建反馈表（服务启动时兜底调用，防止部署后忘记建表）。"""
    with db_cursor(commit=True) as cur:
        cur.execute(FEEDBACK_DDL)


def save_feedback(session_id, mode, rating, reason, question, answer):
    """保存一条用户反馈，返回自增 id。"""
    with db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO feedback (session_id, mode, rating, reason, question, answer)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (session_id, mode, rating, reason, question, answer),
        )
        return cur.lastrowid


def list_feedback(limit=50):
    """按时间倒序读取最近反馈。"""
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT id, session_id, mode, rating, reason, question, answer, created_at
            FROM feedback
            ORDER BY id DESC
            LIMIT %s
            """,
            (limit,),
        )
        return cur.fetchall()


def check_db():
    """健康检查：能执行 SELECT 1 即视为可用。"""
    try:
        with db_cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
        return True
    except Exception as e:
        logger.warning("数据库健康检查失败: %s %s", type(e).__name__, str(e)[:200])
        return False


if __name__ == "__main__":
    # 自检：python -m src.db
    print("1) 连接测试...")
    init_tables()
    with db_cursor() as cur:
        cur.execute("SHOW TABLES")
        names = [list(r.values())[0] for r in cur.fetchall()]
    print("2) 当前库", DB_NAME, "的表：", names)
    print("3) 数据库健康检查：", check_db())
