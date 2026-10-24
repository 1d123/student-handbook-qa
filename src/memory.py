# 会话记忆：按session_id把聊天记录存成JSON文件



import json
import os
# langchain的记忆基类，规定必须实现：messages属性，add_messages方法，clear方法
from langchain_core.chat_history import BaseChatMessageHistory
# messages_from_dict:字典列表转消息对象列表
# HumanMessage:用户消息，AIMessage：助手消息
# messages_to_dict:消息对象列表转字典列表
from langchain_core.messages import messages_from_dict, HumanMessage, AIMessage, messages_to_dict
# 聊天记录目录
from src.config import CHAT_HISTORY_DIR



class FileChatMessageHistory(BaseChatMessageHistory):

    def __init__(self, session_id, storage_path=CHAT_HISTORY_DIR):
        # 构造函数：session_id：个人会话id，storage_path:存放目录
        self.session_id = session_id
        self.storage_path = str(storage_path)
        # 目录不存在就创建，存在就不报错
        os.makedirs(self.storage_path, exist_ok=True)
        # 拼此会话记忆完整路径
        self.file_path = os.path.join(self.storage_path, self.session_id)

    # 加这个可以不加括号就能调用
    @property
    def messages(self):
        """读取并返回消息对象列表"""
        if not os.path.exists(self.file_path):
            # 如果文件不存在（首次对话）
            return []
        with open(self.file_path, "r", encoding="utf-8") as f:
            # 读出json（是个字典列表）
            data = json.load(f)
        # 转成消息对象列表返回
        return messages_from_dict(data)

    def add_messages(self, messages):
        """追加信息并写回文件"""
        # 把已有的消息读出来
        history = self.messages
        # 在末尾追加新消息
        history.extend(messages)
        with open(self.file_path, "w", encoding="utf-8") as f:
            # 把消息对象列表转成字典列表再写入
            # ensure_ascil=False:中文原样保存，indent=2：每个层级缩进2格
            json.dump(messages_to_dict(history), f, ensure_ascii=False, indent=2)

    def clear(self) -> None:
        """清空此会话的全部记录"""
        if os.path.exists(self.file_path):
            # 如果文件存在
            os.remove(self.file_path)



if __name__ == '__main__':
    # 测试
    session_id = "1"
    history = FileChatMessageHistory(session_id)
    history.clear()
    history.add_messages([HumanMessage(content="旷课怎么处罚？")])
    history.add_messages([AIMessage(content="按旷课学时给予处分")])
    for m in history.messages:
        print(m.type, "|", m.content)
    history.clear()
