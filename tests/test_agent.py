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


def test_ask_agent_fallback(monkeypatch):
    def boom():
        raise RuntimeError("模型挂了")

    monkeypatch.setattr(agent, "get_agent", boom)
    monkeypatch.setattr(agent, "answer_stream", lambda question: iter(["降级回答"]))
    answer, used = agent.ask_agent("旷课怎么处罚？")
    assert answer == "降级回答"
    assert used == ["fallback_rag"]
