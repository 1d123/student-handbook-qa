# -*- coding: utf-8 -*-
"""Agent 测试：工具函数与降级逻辑，不调用真实模型、不读真实文件。"""

import src.agent as agent


def test_lookup_articles_found(monkeypatch):
    monkeypatch.setattr(
        agent,
        "_clean_txt",
        "前文……第三十二条 学生应当遵守课堂纪律……后文……另一份制度 第三十二条 其他规定……",
    )
    result = agent.lookup_articles.invoke("第三十二条")
    assert "共找到" in result
    assert "第三十二条" in result


def test_lookup_articles_not_found(monkeypatch):
    monkeypatch.setattr(agent, "_clean_txt", "这里没有条号")
    result = agent.lookup_articles.invoke("第九十九条")
    assert "未找到" in result


def test_search_handbook_has_chunk_label(monkeypatch):
    class FakeDoc:
        page_content = "旷课按学时处分"

    monkeypatch.setattr(agent, "search", lambda query: [FakeDoc()])
    result = agent.search_handbook.invoke("旷课")
    assert "【片段1】" in result
    assert "旷课按学时处分" in result


def test_lookup_articles_capped_at_three(monkeypatch):
    """条号重复很多时最多返回 3 处，避免工具输出过长。"""
    monkeypatch.setattr(
        agent,
        "_clean_txt",
        "第三十二条 规定一；第三十二条 规定二；第三十二条 规定三；第三十二条 规定四；",
    )
    result = agent.lookup_articles.invoke("第三十二条")
    assert "共找到3处" in result


def test_ask_agent_fallback(monkeypatch):
    """Agent 失败降级普通 RAG 时，历史也要继续传下去。"""
    caught = {}

    def boom():
        raise RuntimeError("模型挂了")

    def fake_stream(question, history=""):
        caught["question"] = question
        caught["history"] = history
        yield "降级回答"

    monkeypatch.setattr(agent, "get_agent", boom)
    monkeypatch.setattr(agent, "answer_stream", fake_stream)
    answer, used = agent.ask_agent("那这个要扣几分？", "用户：旷课怎么处罚？\n")
    assert answer == "降级回答"
    assert used == ["fallback_rag"]
    assert "旷课怎么处罚" in caught["history"]
