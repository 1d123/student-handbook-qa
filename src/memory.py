# 会话记忆：按session_id把聊天记录存成JSON文件



# 基类：规定必须实现messages属性、add_messages方法、clear方法
from langchain_core.chat_history import BaseChatMessageHistory
# HumanMessage:用户消息，AIMessage：助手消息
from langchain_core.messages import HumanMessage, AIMessage
# 拿到数据库连接
from src.db import get_connection



class MySQLChatMessageHistory(BaseChatMessageHistory):

    def __init__(self, session_id):
        # 构造函数：session_id：个人会话id
        self.session_id = session_id
        # 确保会话表有这个会话
        self._ensure_session()

    def _ensure_session(self):
        """内部方法：确保chat_sessions里有这条会话（存在就忽略）"""
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    # INSERT IGNORE:UNIQUE冲突时跳过，不报1062
                    "INSERT IGNORE INTO chat_sessions (session_id) VALUES (%s)",
                    (self.session_id,)
                )
            conn.commit()
        finally:
            conn.close()




    # 加这个可以不加括号就能调用
    @property
    def messages(self):
        """读取这个会话的全部消息（按插入顺序）"""
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    # 按会话查：ORDER BY id ASC 保证顺序
                    "SELECT role, content FROM chat_messages WHERE session_id = %s ORDER BY id ASC",
                    (self.session_id)
                )
                # DictCursor-字典列表
                rows = cur.fetchall()
        finally:
            conn.close()
        result = []
        for row in rows:
            if row["role"] == "human":
                result.append(HumanMessage(content=row["content"]))
            else:
                result.append(AIMessage(content=row["content"]))
        # 返回消息列表
        return result




    def add_messages(self, messages):
        """追加若干条消息"""
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                for msg in messages:
                    if msg.type == "human":
                        role = "human"
                    else:
                        role = "ai"
                    cur.execute(
                        "INSERT INTO chat_messages (session_id, role, content) VALUES (%s, %s, %s)",
                        (self.session_id, role, msg.content)
                    )
            conn.commit()
        finally:
            conn.close()






    def clear(self) -> None:
        """清空此会话的全部记录"""
        conn = get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM chat_messages WHERE session_id = %s",
                    (self.session_id)
                )
            conn.commit()
        finally:
            conn.close()



if __name__ == '__main__':
    # 测试
    history = MySQLChatMessageHistory(session_id="selftest_db")
    history.clear()
    history.add_messages([HumanMessage(content="旷课怎么处罚？")])
    history.add_messages([AIMessage(content="按旷课学时给予处分")])
    print("消息条数：", len(history.messages))
    for m in history.messages:
        print(m.type, "|", m.content)
    history.clear()
    print("清理后条数：", len(history.messages))
