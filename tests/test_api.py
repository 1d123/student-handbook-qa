# 测试接口：健康检查、流式问答、参数校验




# 发HTTP请求
import requests
# 接口地址
BASE = "http://127.0.0.1:8000"

def test_health():
    """测试健康检查接口"""
    # 发get请求，最多等10秒
    r = requests.get(BASE + "/health", timeout=10)
    # 结果：正常应为(200 {"status": "ok"})
    print("状态码:", r.status_code, "| 返回:", r.json())

def test_ask_stream():
    """测试流式回答接口"""
    with requests.post(
        # 发post请求
        # 地址
        BASE + "/ask",
        # 请求体json
        json={"question": "旷课怎么处罚？"},
        # 流式开启
        stream=True,
        # 最多等120秒
        timeout=120
    ) as r:
        # 200为正常
        print("状态码：", r.status_code)
        # iter_content一块一块读
        for chunk in r.iter_content(chunk_size=None, decode_unicode=True):
            print(chunk, end="", flush=True)
    print()

def test_empty_question():
    """测试参数校验"""
    # 传空问题
    r = requests.post(BASE + "/ask", json={"question": ""}, timeout=10)
    print("状态码：", r.status_code, "200为正常，422请求体校验失败")

if __name__ == '__main__':
    print("/health")
    test_health()
    print()
    print("/ask")
    test_ask_stream()
    print()
    print("空问题")
    test_empty_question()