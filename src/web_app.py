# 网页前端：调后端接口，支持流式/agent两种模式



# uuid:生成随机会话ID
import uuid
# 调后端接口
import requests
# 网页框架
import streamlit as st
# 会话记忆（按session_id存json）
from src.memory import MySQLChatMessageHistory
from langchain_core.messages import HumanMessage, AIMessage
from src.config import API_BASE_URL, get_service_api_key
# 后端地址
from src.config import API_BASE_URL

# 设置网页标题和图标
st.set_page_config(page_title="学生手册问答助手", page_icon="📖")

if "session_id" not in st.session_state:
    # 页面状态里没有会话 id（首次打开，或刷新后）
    if "sid" in st.query_params:
        # URL 里带着 sid（刷新后的地址形如 ?sid=ab12cd34）
        st.session_state["session_id"] = st.query_params["sid"]
        # 直接沿用旧 id，历史就能读回来
    else:
        # URL 里没有 sid（第一次访问）
        sid = uuid.uuid4().hex[:8]
        # 生成 8 位随机 id
        st.session_state["session_id"] = sid
        # 存进页面状态
        st.query_params["sid"] = sid
        # 写进 URL，刷新后才能读到

# 用这个id创建记忆对象
history = MySQLChatMessageHistory(session_id=st.session_state["session_id"])

if "messages" not in st.session_state:
    # 第一次加载：把历史记录从json读进页面
    # 页面消息列表
    st.session_state["messages"] = []
    for m in history.messages:
        # 遍历历史消息
        if m.type == "human":
            role = "user"
        else:
            role = "assistant"
        st.session_state["messages"].append({"role": role, "content": m.content})

# 大标题
st.title("📖 学生手册问答助手")
# 说明文字
st.caption("基于RAG：混合检索(BM25+向量) + BGE重排 | 数据来源：广州铁路职业技术学院学生手册 2024 版")

with st.sidebar:
    # 侧边栏
    st.header("设置")
    mode = st.radio(
        # 单选按钮：选回答模式
        "回答模式",
        ["普通(流式)", "Agent(自动调工具)"]
    )
    # 说明
    st.caption("普通模式：快速流式回答。Agent模式：模型自己决定调用检索/条号查询工具，时间较长")

    if st.button("清空本次会话"):
        # 点击清空按钮
        # 删掉json文件
        history.clear()
        # 清空页面状态
        st.session_state["messages"] = []
        # 重新运行页面
        st.rerun()

for msg in st.session_state["messages"]:
    # 逐条显示历史消息
    # 按角色显示气泡
    with st.chat_message(msg["role"]):
        # 内容
        st.markdown(msg["content"])

# 底部输入框
question = st.chat_input("请输入问题：")

if question:
    # 用户输入了问题
    # 历史对话文字（发给后端拼在问题前）
    history_text = ""
    for m in history.messages[-6: ]:
        # 只取最近6条
        if m.type == "human":
            who = "用户"
        else:
            who = "助手"
        # 每条最多100字
        history_text += who + ":" + m.content[:100] + "\n"

    # 把用户问题加进页面状态
    st.session_state["messages"].append({"role": "user", "content": question})

    with st.chat_message("user"):
        # 用户气泡
        st.markdown(question)
        # 显示用户的问题

    with st.chat_message("assistant"):
        # 助手气泡
        answer = ""
        # 先准备空答案，防止异常时变量不存在

        if mode.startswith("Agent"):
            # Agent 模式（非流式）
            with st.spinner("Agent 正在思考并调用工具（约 15-40 秒）..."):
                try:
                    r = requests.post(
                        API_BASE_URL + "/agent",
                        json={"question": question},
                        # 带上接口钥匙
                        headers={"X-API-key": get_service_api_key()},
                        timeout=180,
                    )
                    # 发请求
                    data = r.json()
                    # 解析 JSON
                    answer = data["answer"]
                    # 取答案
                    st.markdown(answer)
                    # 显示答案
                    used = data.get("tools_used", [])
                    # 取工具列表
                    if len(used) > 0:
                        # 有调用工具时
                        st.caption("本次调用工具：" + "、".join(used))
                        # 小字显示
                except Exception as e:
                    # 出错时
                    answer = "调用失败：" + str(e)
                    # 拼错误信息
                    st.error(answer)
                    # 红色提示
        else:
            # 普通模式（流式）
            def gen():
                # 生成器：把后端流式内容转发给页面
                try:
                    with requests.post(
                            API_BASE_URL + "/ask",
                            json={"question": question, "history": history_text},
                            # 带上接口钥匙
                            headers={"X-API-Key": get_service_api_key()},
                            stream=True,
                            timeout=180,
                    ) as r:
                        # 流式请求
                        if r.status_code != 200:
                            # 接口报错
                            yield "接口返回错误，状态码：" + str(r.status_code)
                            # 给提示
                            return
                            # 结束
                        for chunk in r.iter_content(chunk_size=None, decode_unicode=True):
                            # 逐块读
                            yield chunk
                            # 交给页面
                except requests.exceptions.ConnectionError:
                    # 后端没启动
                    yield "连不上后端，请先启动：python -m uvicorn src.api.main:app"
                    # 提示


            answer = st.write_stream(gen())
            # 流式显示，并返回完整字符串

        st.session_state["messages"].append({"role": "assistant", "content": answer})
        # 答案存进页面状态
        history.add_messages([HumanMessage(content=question), AIMessage(content=answer)])
        # 两条消息写入 JSON 文件
