# -*- coding: utf-8 -*-
"""多轮检索查询改写测试（不调用模型/网络）。"""

import src.retrieval as retrieval
from src.config import RERANK_CANDIDATE_K
from src.retrieval import build_retrieval_query


def test_no_history_returns_question():
    assert build_retrieval_query("旷课怎么处罚？", "") == "旷课怎么处罚？"


def test_short_question_uses_previous_user_question():
    history = "用户：旷课怎么处罚？\n助手：按学时给予处分。\n"
    result = build_retrieval_query("那这个要扣几分?", history)
    assert "旷课怎么处罚" in result
    assert "那这个要扣几分" in result


def test_pronoun_question_uses_previous_user_question():
    history = "用户：奖学金一等多少钱\n助手：一等 2000 元。\n"
    result = build_retrieval_query("它需要什么条件", history)
    assert "奖学金一等多少钱" in result


def test_complete_short_questions_not_rewritten():
    """完整的中短问题不能被上一轮话题带偏（回归测试）。"""
    history = "用户：旷课怎么处罚？\n助手：按学时给予处分。\n"
    questions = [
        "旷课多少学时会被开除",
        "转专业要走哪些流程",
        "晚归三次怎么处理",
        "还有哪些奖学金",
        "这学期期末考试安排",
        "奖学金申请条件是什么",
    ]
    for q in questions:
        assert build_retrieval_query(q, history) == q, q


def test_pronoun_question_uses_previous_user_question_2():
    history = "用户：奖学金一等多少钱\n助手：一等 2000 元。\n"
    # 含指代"上述"，应补上下文
    result = build_retrieval_query("上述金额什么时候发", history)
    assert "奖学金一等多少钱" in result
    # 极短追问，应补上下文
    result2 = build_retrieval_query("扣几分?", history)
    assert "奖学金一等多少钱" in result2


def test_ellipsis_followup_uses_context():
    history = "用户：旷课怎么处罚？\n助手：按学时给予处分。\n"
    assert "旷课怎么处罚" in build_retrieval_query("还有呢", history)
    assert "旷课怎么处罚" in build_retrieval_query("那呢", history)


def test_history_without_user_line_returns_question():
    assert build_retrieval_query("那这个呢", "助手：你好") == "那这个呢"


def test_search_truncates_ensemble_candidates(monkeypatch):
    """EnsembleRetriever 返回两路并集，线上截断后才能和评测口径一致。"""
    docs = [object() for _ in range(RERANK_CANDIDATE_K + 4)]
    captured = {}

    class FakeHybrid:
        def invoke(self, question):
            return docs

    def fake_get_hybrid():
        return FakeHybrid()

    def fake_rerank(question, candidates, reranker):
        captured["count"] = len(candidates)
        return candidates[:3]

    monkeypatch.setattr(retrieval, "get_hybrid_retriever", fake_get_hybrid)
    monkeypatch.setattr(retrieval, "get_reranker", lambda: object())
    monkeypatch.setattr(retrieval, "rerank", fake_rerank)

    result = retrieval.search("旷课怎么处分？")
    assert captured["count"] == RERANK_CANDIDATE_K
    assert len(result) == 3
