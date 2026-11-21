# -*- coding: utf-8 -*-
"""会话记忆（MySQL 版）：按 session_id 读写 chat_messages。"""

from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import HumanMessage, AIMessage

from src.config import MEMORY_MAX_MESSAGES
from src.db import db_cursor


class MySQLChatMessageHistory(BaseChatMessageHistory):
    """基于 MySQL 的会话记忆。"""

    def __init__(self, session_id):
        self.session_id = session_id
        self.ensure_session()

    def ensure_session(self):
        """确保 chat_sessions 里有这条会话（已存在则忽略）。"""
        with db_cursor(commit=True) as cur:
            cur.execute(
                "INSERT IGNORE INTO chat_sessions (session_id) VALUES (%s)",
                (self.session_id,),
            )

    @property
    def messages(self):
        """读取最近 MEMORY_MAX_MESSAGES 条消息（按时间正序返回）。"""
        with db_cursor() as cur:
            cur.execute(
                "SELECT role, content FROM chat_messages "
                "WHERE session_id = %s ORDER BY id DESC LIMIT %s",
                (self.session_id, MEMORY_MAX_MESSAGES),
            )
            rows = cur.fetchall()
        result = []
        # 上面倒序取最近 N 条，这里反转回正序
        for row in reversed(rows):
            if row["role"] == "human":
                result.append(HumanMessage(content=row["content"]))
            else:
                result.append(AIMessage(content=row["content"]))
        return result

    def add_messages(self, messages):
        """追加若干条消息（同一事务，失败回滚）。"""
        with db_cursor(commit=True) as cur:
            for msg in messages:
                role = "human" if msg.type == "human" else "ai"
                cur.execute(
                    "INSERT INTO chat_messages (session_id, role, content) VALUES (%s, %s, %s)",
                    (self.session_id, role, msg.content),
                )

    def clear(self):
        """只清空消息，保留会话行。

        为什么保留：前端会把 history 对象缓存在 st.cache_resource 里，
        clear 之后再提问不会重新走 __init__，如果删了会话行，
        后续消息就变成"没有会话的孤儿消息"。
        """
        with db_cursor(commit=True) as cur:
            cur.execute(
                "DELETE FROM chat_messages WHERE session_id = %s",
                (self.session_id,),
            )


if __name__ == "__main__":
    history = MySQLChatMessageHistory(session_id="selftest_db")
    history.clear()
    history.add_messages([HumanMessage(content="旷课怎么处罚？")])
    history.add_messages([AIMessage(content="按旷课学时给予处分。")])
    print("消息条数：", len(history.messages))
    for m in history.messages:
        print(m.type, "|", m.content)
    history.clear()
    print("清理后条数：", len(history.messages))
