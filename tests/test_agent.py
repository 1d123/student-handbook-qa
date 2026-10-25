# 测试/agent接口：看模型会不会自己选工具



import requests
BASE = "http://127.0.0.1:8000"
tests = [
        "旷课怎么处罚？",
        "第三十二条讲的是什么？",
        "血迹管理细则里的第三十二条讲的什么？"
    ]
for q in tests:
    r = requests.post(BASE + "/agent", json={"question": q}, timeout=180)
    data = r.json()
    print(q)
    print(data["tools_used"])
