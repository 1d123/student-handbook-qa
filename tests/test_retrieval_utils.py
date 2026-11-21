# -*- coding: utf-8 -*-
"""多轮检索查询改写测试（不调用模型/网络）。"""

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


def test_long_question_not_rewritten():
    history = "用户：旷课怎么处罚？\n助手：按学时给予处分。\n"
    question = "请问宿舍晚归被登记三次会有什么处理规定和要求？"
    assert build_retrieval_query(question, history) == question


def test_history_without_user_line_returns_question():
    assert build_retrieval_query("那这个呢", "助手：你好") == "那这个呢"
