# Agent：两个工具 + 能自主调工具的Agent

# 打印日志
import logging
# 本模块的logger
logger = logging.getLogger(__name__)
from langchain.agents import create_agent
from langchain_core.tools import tool
from src.config import CLEAN_TXT_PATH, AGENT_RECURSION_LIMIT, AGENT_TIMEOUT
from src.retrieval import search, build_model, answer_stream

with open(CLEAN_TXT_PATH, "r", encoding="utf-8") as f:
    # 一次读进内存
    CLEAN_TXT = f.read()

@tool(description="在学生手册里检索与问题相关的条款，传入用户的问题。回答制度类问题前先用这个工具查资料")
def search_handbook(query: str) -> str:
    """
    :param query: 模型从用户话里提取的检索词
    """
    # 复用检索层：混合+重排 取前3块
    docs = search(query)
    # 存每块正文
    parts = []
    for d in docs:
        # 遍历检索结果
        # 取正文
        parts.append(d.page_content)
    return "\n\n".join(parts)

@tool(description="按条号精确查询条款原文，传入条号（如：第三十二条）。注意：本手册由多份制度汇编而成，条号会重复，本工具会返回所有匹配处及其上下文。若结果指向多份不同制度，先向用户确认是哪一份制度。")
def lookup_articles(article_no: str) -> str:
    """
    :param article_no: 模型传入的条号
    """
    # 存每处匹配
    found = []
    # 从第0个字符开始找
    start = 0

    while True:
        # 循环找出所有出现位置（最多取3处）
        # 找条号出现位置，找不到返回-1
        pos = CLEAN_TXT.find(article_no, start)
        if pos < 0:
            # 返回-1小于0找不到了
            break
        before = CLEAN_TXT[max(0, pos - 80):pos].replace("\n", " ")
        # 取前面 80 字当上下文
        after = CLEAN_TXT[pos:pos + 100].replace("\n", " ")
        # 取后面 100 字当条文内容
        found.append((before, after))
        # 存入列表
        start = pos + len(article_no)
        # 关键：把起点往后移，否则死循环
        if len(found) >= 3:
            # 最多取3处
            break
    if len(found) == 0:
        # 一处都没找到
        return "手册中未找到此条例"

    # 存格式化后的每处
    lines = []

    for i, item in enumerate(found, 1):
        # 给每一处编号
        # 拼成一行
        lines.append("【第】" + str(i) + "处】上文：" + item[0] + "-" + item[1])
    header = "共找到" + str(len(found)) + "处："
    return header + "\n" + "\n\n".join(lines)

# 系统提示词
SYSTEM_PROMPT = (
    # 先查再答：
    "你是学生手册问答助手，回答任何问题前先调用工具查资料"
    # 不许编造
    "只根据工具返回的资料回答,资料里找不到就回复：手册中未找到相关条例"
    # 添加限制
    "不要编造"
)

# agent只创建一次
_agent = None

def get_agent():
    """拿到Agent"""
    global _agent
    if _agent is None:
        # 第一次调用是空的
        _agent = create_agent(
            model=build_model(),
            tools=[search_handbook, lookup_articles],
            system_prompt=SYSTEM_PROMPT
        )
    return _agent

def ask_agent(question):
    # 定义函数：调用 Agent，返回（答案, 用过的工具名列表）
    try:
        # 尝试走 Agent
        result = get_agent().invoke(
            {"messages": [{"role": "user", "content": question}]},
            # Agent 输入格式：消息列表
            config={"recursion_limit": AGENT_RECURSION_LIMIT},
            # config：运行时配置字典
            #   recursion_limit（整数）：最多执行几步
            #     谁生效：LangGraph 运行时
            #     不加会怎样：模型可能反复调工具，走几十步（就是之前卡死的根源）
            #     备选：4（更严格）/ 10（更宽松）
        )
        # 调用结束
    except Exception as e:
        # Agent 失败（超时/打转/接口错误）
        logger.error("Agent 失败，降级为普通 RAG: %s %s", type(e).__name__, str(e)[:200])
        # 日志
        text = ""
        # 降级结果的累积变量
        for piece in answer_stream(question):
            # 直接退回普通 RAG 链路
            text += piece
            # 拼起来
        return text, ["fallback_rag"]
        # 返回答案；工具列表标记为降级

    messages = result["messages"]
    # 取出本次对话的全部消息
    final = messages[-1]
    # 最后一条就是最终回答
    used = []
    # 空列表：收集工具名
    for m in messages:
        # 遍历消息
        if hasattr(m, "tool_calls") and m.tool_calls:
            # 这条消息在调工具
            for tc in m.tool_calls:
                # 每次调用
                used.append(tc["name"])
                # 记录工具名
    return final.content, used
    # 返回答案 + 工具列表


if __name__ == '__main__':
    # 测试
    tests = [
        "旷课怎么处罚？",
        "第三十二条讲的是什么？",
        "学籍管理细则里的第三十二条讲的什么？"
    ]
    for q in tests:
        answer, used = ask_agent(q)
        print(q)
        print(used)
        print("答：", str(answer)[:300])
        # 打印答案前 300 字（防止刷屏）
        print()
        # 空行分隔