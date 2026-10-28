# 测试/agent接口：看模型会不会自己选工具



import requests
# 读接口key
from src.config import get_service_api_key
# 公共请求头
HEADERS = {"X-API-key": get_service_api_key()}
BASE = "http://127.0.0.1:8000"
tests = [
        "旷课怎么处罚？",
        "第三十二条讲的是什么？",
        "血迹管理细则里的第三十二条讲的什么？"
    ]
for q in tests:
    r = requests.post(BASE + "/agent", json={"question": q}, headers=HEADERS, timeout=180)
    data = r.json()
    print(q)
    print(data["tools_used"])
