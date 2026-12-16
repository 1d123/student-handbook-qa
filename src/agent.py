# -*- coding: utf-8 -*-
"""Agent：两个工具 + 能自主调工具的 Agent。"""

# 打印日志
import logging

# 本模块的 logger
logger = logging.getLogger(__name__)

from langchain.agents import create_agent
from langchain_core.tools import tool

from src.config import CLEAN_TXT_PATH, AGENT_RECURSION_LIMIT
from src.retrieval import search, build_model, answer_stream

# 清洗文本缓存：用到时才加载，避免 import 阶段读文件（容器里没挂 data 会崩）
_clean_txt = None


def get_clean_txt():
    """懒加载清洗后的手册文本（只读一次）。"""
    global _clean_txt
    if _clean_txt is None:
        with open(CLEAN_TXT_PATH, "r", encoding="utf-8") as f:
            _clean_txt = f.read()
    return _clean_txt


@tool(description="在学生手册里检索与问题相关的条款，传入用户的问题。回答制度类问题前先用这个工具查资料")
def search_handbook(query: str) -> str:
    """语义检索工具。

    :param query: 模型从用户话里提取的检索词
    """
    docs = search(query)
    parts = []
    for i, d in enumerate(docs, 1):
        # 带片段编号，便于最终回答引用
        parts.append("【片段" + str(i) + "】" + d.page_content)
    return "\n\n".join(parts)


@tool(description="按条号精确查询条款原文，传入条号（如：第三十二条）。注意：本手册由多份制度汇编而成，条号会重复；本工具最多返回前 3 处匹配及其上下文。若结果指向多份不同制度，先向用户确认是哪一份制度。")
def lookup_articles(article_no: str) -> str:
    """按条号查原文工具。

    :param article_no: 模型传入的条号
    """
    text = get_clean_txt()
    found = []
    start = 0
    while True:
        pos = text.find(article_no, start)
        if pos < 0:
            break
        before = text[max(0, pos - 80):pos].replace("\n", " ")
        after = text[pos:pos + 100].replace("\n", " ")
        found.append((before, after))
        # 关键：把起点往后移，否则死循环
        start = pos + len(article_no)
        if len(found) >= 3:
            break
    if len(found) == 0:
        return "手册中未找到此条例"
    lines = []
    for i, item in enumerate(found, 1):
        lines.append("【第" + str(i) + "处】上文：" + item[0] + "-" + item[1])
    return "共找到" + str(len(found)) + "处：\n" + "\n\n".join(lines)


# 系统提示词：先查再答、禁止编造、说明范围
SYSTEM_PROMPT = (
    "你是学生手册问答助手。回答任何问题前先调用工具查资料。"
    "只根据工具返回的资料回答，资料里找不到就回复：手册中未找到相关条例。"
    "与手册无关的问题（闲聊、其他学校等）回复：此问题不在回答范围内。"
    "不要编造。回答时尽量标注依据片段编号。"
)

# agent 只创建一次
_agent = None


def get_agent():
    """拿到 Agent（懒加载）。"""
    global _agent
    if _agent is None:
        _agent = create_agent(
            model=build_model(),
            tools=[search_handbook, lookup_articles],
            system_prompt=SYSTEM_PROMPT,
        )
    return _agent


def ask_agent(question, history_text=""):
    """调用 Agent，返回（答案, 用过的工具名列表）。

    :param question: 用户当前问题
    :param history_text: 最近几轮对话文本（可选，用于多轮上下文）
    """
    try:
        if history_text:
            content = history_text.rstrip() + "\n当前问题：" + question
        else:
            content = question
        result = get_agent().invoke(
            {"messages": [{"role": "user", "content": content}]},
            config={"recursion_limit": AGENT_RECURSION_LIMIT},
        )
    except Exception as e:
        # logger.exception 会带完整堆栈，便于排查 Agent 失败原因
        logger.exception("Agent 失败，降级为普通 RAG: %s %s", type(e).__name__, str(e)[:200])
        text = ""
        # 降级时也把多轮历史传给普通 RAG，避免上下文丢失
        for piece in answer_stream(question, history_text):
            text += piece
        return text, ["fallback_rag"]

    messages = result["messages"]
    final = messages[-1]
    used = []
    for m in messages:
        if hasattr(m, "tool_calls") and m.tool_calls:
            for tc in m.tool_calls:
                used.append(tc["name"])
    return final.content, used


if __name__ == "__main__":
    tests = [
        "旷课怎么处罚？",
        "第三十二条讲的是什么？",
    ]
    for q in tests:
        answer, used = ask_agent(q)
        print(q)
        print(used)
        print("答：", str(answer)[:300])
        print()
