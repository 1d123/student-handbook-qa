# -*- coding: utf-8 -*-
"""网页前端：调后端接口，支持普通流式 / Agent 两种模式。"""

# uuid：生成随机会话 ID
import uuid

# 调后端接口
import requests
# 网页框架
import streamlit as st
from langchain_core.messages import HumanMessage, AIMessage

from src.config import API_BASE_URL, get_service_api_key
from src.memory import MySQLChatMessageHistory

# 页面配置
st.set_page_config(page_title="学生手册问答助手", page_icon="📖")

# 会话 ID：优先从 URL 取（刷新不丢），否则新生成 12 位
if "session_id" not in st.session_state:
    if "sid" in st.query_params:
        st.session_state["session_id"] = st.query_params["sid"]
    else:
        sid = uuid.uuid4().hex[:12]
        st.session_state["session_id"] = sid
        st.query_params["sid"] = sid


@st.cache_resource(show_spinner=False)
def get_history(session_id):
    """按 session_id 缓存记忆对象，避免每次 rerun 都连数据库。"""
    return MySQLChatMessageHistory(session_id=session_id)


try:
    history = get_history(st.session_state["session_id"])
except Exception as e:
    # 数据库不可用时给出明确提示，而不是整页崩掉
    st.error("连接数据库失败，请检查 MySQL 是否启动：" + str(e)[:200])
    st.stop()

# 首次加载：把历史读进页面；数据库异常时提示但不白屏
if "messages" not in st.session_state:
    st.session_state["messages"] = []
    try:
        for m in history.messages:
            role = "user" if m.type == "human" else "assistant"
            st.session_state["messages"].append({"role": role, "content": m.content})
    except Exception as e:
        st.error("读取历史记录失败：" + str(e)[:200])

st.title("📖 学生手册问答助手")
st.caption("基于RAG：混合检索(BM25+向量) + BGE重排 | 数据来源：广州铁路职业技术学院学生手册 2024 版")

with st.sidebar:
    st.header("设置")
    mode = st.radio("回答模式", ["普通(流式)", "Agent(自动调工具)"])
    st.caption("普通模式：快速流式回答。Agent模式：模型自己决定调用检索/条号查询工具，时间较长（非流式）")

    if st.button("清空本次会话"):
        try:
            history.clear()
        except Exception as e:
            st.error("清空失败：" + str(e)[:200])
        st.session_state["messages"] = []
        st.rerun()

# 展示历史消息
for msg in st.session_state["messages"]:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

question = st.chat_input("请输入问题：")

if question:
    # 长度限制与后端保持一致
    if len(question) > 500:
        st.warning("问题太长了（最多 500 字），请精简后再问")
        st.stop()

    # 拼最近 6 条历史（每条最多 100 字），带上角色
    history_text = ""
    try:
        recent = history.messages[-6:]
    except Exception:
        recent = []
    for m in recent:
        who = "用户" if m.type == "human" else "助手"
        history_text += who + "：" + m.content[:100] + "\n"

    st.session_state["messages"].append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    headers = {
        "X-API-Key": get_service_api_key(),
        # 让后端按会话限流（而不是所有用户共用代理 IP 的桶）
        "X-Session-ID": st.session_state["session_id"],
    }

    with st.chat_message("assistant"):
        answer = ""

        if mode.startswith("Agent"):
            # Agent 模式：非流式，后端返回完整 JSON
            with st.spinner("Agent 正在思考并调用工具（约 15-40 秒）..."):
                try:
                    r = requests.post(
                        API_BASE_URL + "/agent",
                        json={"question": question, "history": history_text},
                        headers=headers,
                        timeout=90,
                    )
                    data = r.json()
                    if r.status_code != 200:
                        answer = data.get("answer", "服务暂时不可用，请稍后重试")
                        st.warning(answer)
                    else:
                        answer = data.get("answer", "")
                        st.markdown(answer)
                        used = data.get("tools_used", [])
                        if used:
                            st.caption("本次调用工具：" + "、".join(used))
                except Exception as e:
                    answer = "调用失败：" + str(e)[:200]
                    st.error(answer)
        else:
            # 普通模式：流式转发
            def gen():
                try:
                    with requests.post(
                        API_BASE_URL + "/ask",
                        json={"question": question, "history": history_text},
                        headers=headers,
                        stream=True,
                        timeout=120,
                    ) as r:
                        if r.status_code != 200:
                            yield "接口返回错误，状态码：" + str(r.status_code)
                            return
                        for chunk in r.iter_content(chunk_size=None, decode_unicode=True):
                            yield chunk
                except requests.exceptions.ConnectionError:
                    yield "连不上后端，请先启动：python -m uvicorn src.api.main:app"
                except Exception as e:
                    yield "请求失败：" + str(e)[:200]

            answer = st.write_stream(gen())

        st.session_state["messages"].append({"role": "assistant", "content": answer})
        # 写入会话记忆（失败不影响页面）
        try:
            history.add_messages([HumanMessage(content=question), AIMessage(content=answer)])
        except Exception as e:
            st.warning("保存对话失败：" + str(e)[:200])
