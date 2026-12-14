# -*- coding: utf-8 -*-
"""接口测试：TestClient + monkeypatch，不依赖外部服务、不消耗模型额度。"""

import time

from fastapi.testclient import TestClient

import src.api.main as api
from src.config import get_service_api_key

# 不进入 with，避免触发 startup 预热（加载模型）
client = TestClient(api.app)
HEADERS = {"X-API-Key": get_service_api_key()}


def setup_function(function):
    """每个测试前清空限流窗口。"""
    api._rate_window.clear()


def test_health_ok(monkeypatch):
    monkeypatch.setattr(api, "check_db", lambda: True)
    monkeypatch.setattr(api, "check_vector_store", lambda: True)
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_health_degraded(monkeypatch):
    monkeypatch.setattr(api, "check_db", lambda: False)
    monkeypatch.setattr(api, "check_vector_store", lambda: True)
    r = client.get("/health")
    assert r.status_code == 503
    assert r.json()["status"] == "degraded"
    assert r.json()["db"] is False


def test_ask_requires_key():
    r = client.post("/ask", json={"question": "旷课怎么处罚？"})
    assert r.status_code == 401


def test_ask_stream_ok(monkeypatch):
    def fake_stream(question, history=""):
        yield "按旷课学时处分"
        yield "【片段1】"

    monkeypatch.setattr(api, "answer_stream_safe", fake_stream)
    r = client.post(
        "/ask",
        json={"question": "旷课怎么处罚？", "history": "用户：你好\n"},
        headers=HEADERS,
    )
    assert r.status_code == 200
    assert "按旷课学时处分" in r.text


def test_ask_empty_question(monkeypatch):
    r = client.post("/ask", json={"question": ""}, headers=HEADERS)
    assert r.status_code == 422


def test_ask_too_long(monkeypatch):
    r = client.post("/ask", json={"question": "字" * 501}, headers=HEADERS)
    assert r.status_code == 422


def test_agent_ok(monkeypatch):
    monkeypatch.setattr(
        api, "ask_agent", lambda question, history="": ("回答内容", ["search_handbook"])
    )
    r = client.post("/agent", json={"question": "旷课怎么处罚？"}, headers=HEADERS)
    assert r.status_code == 200
    assert r.json()["answer"] == "回答内容"
    assert r.json()["tools_used"] == ["search_handbook"]


def test_agent_timeout(monkeypatch):
    def slow(question, history=""):
        time.sleep(0.2)
        return "不应该走到这里", []

    monkeypatch.setattr(api, "ask_agent", slow)
    monkeypatch.setattr(api, "AGENT_TIMEOUT", 0.05)
    r = client.post("/agent", json={"question": "x"}, headers=HEADERS)
    assert r.status_code == 504
    assert r.json()["degraded"] is True


def test_agent_exception(monkeypatch):
    def boom(question, history=""):
        raise RuntimeError("模拟工具异常")

    monkeypatch.setattr(api, "ask_agent", boom)
    r = client.post("/agent", json={"question": "x"}, headers=HEADERS)
    assert r.status_code == 503
    assert r.json()["degraded"] is True


def test_feedback_ok(monkeypatch):
    """反馈提交成功：参数正确传到记录函数。"""
    captured = {}

    def fake_record(session_id, mode, rating, reason, question, answer):
        captured["session_id"] = session_id
        captured["mode"] = mode
        captured["rating"] = rating
        captured["reason"] = reason
        captured["question"] = question
        captured["answer"] = answer
        return 7

    monkeypatch.setattr(api, "record_feedback", fake_record)
    r = client.post(
        "/feedback",
        json={
            "session_id": "s1",
            "mode": "normal",
            "rating": 1,
            "reason": "",
            "question": "旷课怎么处罚？",
            "answer": "按学时处分",
        },
        headers=HEADERS,
    )
    assert r.status_code == 200
    assert r.json() == {"ok": True, "id": 7}
    assert captured["rating"] == 1
    assert captured["mode"] == "normal"
    assert captured["question"] == "旷课怎么处罚？"


def test_feedback_requires_key():
    """反馈提交必须带 X-API-Key。"""
    r = client.post("/feedback", json={"rating": 1, "question": "x"})
    assert r.status_code == 401


def test_feedback_invalid_rating(monkeypatch):
    """rating 只能是 1 或 -1。"""
    def fake_record(**kwargs):
        return 1

    monkeypatch.setattr(api, "record_feedback", fake_record)
    r = client.post(
        "/feedback",
        json={"rating": 0, "question": "x"},
        headers=HEADERS,
    )
    assert r.status_code == 422


def test_feedback_list(monkeypatch):
    """反馈查询返回最近记录。"""
    rows = [
        {
            "id": 1,
            "session_id": "s1",
            "mode": "normal",
            "rating": 1,
            "reason": "",
            "question": "旷课怎么处罚？",
            "answer": "按学时处分",
            "created_at": "2026-12-14 12:00:00",
        }
    ]

    def fake_fetch(limit):
        return rows

    monkeypatch.setattr(api, "fetch_feedback", fake_fetch)
    r = client.get("/feedback?limit=5", headers=HEADERS)
    assert r.status_code == 200
    assert r.json()["count"] == 1
    assert r.json()["items"][0]["id"] == 1


def test_rate_window_key_bounded(monkeypatch):
    """随机 session id 不能把限流字典撑爆。"""
    def fake_stream(question, history=""):
        yield "ok"

    monkeypatch.setattr(api, "answer_stream_safe", fake_stream)
    monkeypatch.setattr(api, "RATE_LIMIT_PER_MINUTE", 100)
    monkeypatch.setattr(api, "_MAX_RATE_KEYS", 10)
    api._rate_window.clear()
    for i in range(30):
        client.post(
            "/ask",
            json={"question": "x"},
            headers={**HEADERS, "X-Session-ID": "s" + str(i)},
        )
    assert len(api._rate_window) <= 10


def test_rate_limit(monkeypatch):
    def fake_stream(question, history=""):
        yield "ok"

    monkeypatch.setattr(api, "answer_stream_safe", fake_stream)
    monkeypatch.setattr(api, "RATE_LIMIT_PER_MINUTE", 2)
    api._rate_window.clear()
    assert client.post("/ask", json={"question": "x"}, headers=HEADERS).status_code == 200
    assert client.post("/ask", json={"question": "x"}, headers=HEADERS).status_code == 200
    assert client.post("/ask", json={"question": "x"}, headers=HEADERS).status_code == 429
