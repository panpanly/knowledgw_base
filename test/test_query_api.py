import requests
import json
import time

# 配置
API_BASE = "http://127.0.0.1:8001"
SESSION_ID = "test_session_001"


def test_query_non_stream():
    """测试非流式查询"""
    print("=" * 50)
    print("测试1: 非流式查询")
    print("=" * 50)

    url = f"{API_BASE}/query"
    payload = {
        "query": "你好，请介绍一下知识库的功能",
        "session_id": SESSION_ID,
        "is_stream": False
    }

    try:
        print(f"请求地址: {url}")
        print(f"请求参数: {json.dumps(payload, ensure_ascii=False, indent=2)}")

        response = requests.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json"},
            timeout=30
        )

        print(f"\n状态码: {response.status_code}")
        print(f"响应头: {dict(response.headers)}")

        if response.status_code == 200:
            print(f"响应内容: {json.dumps(response.json(), ensure_ascii=False, indent=2)}")
            print("✅ 非流式接口测试通过！")
        else:
            print(f"❌ 请求失败: {response.text}")

    except requests.exceptions.ConnectionError:
        print("❌ 连接失败！请确认服务是否在 8001 端口运行")
    except Exception as e:
        print(f"❌ 错误: {e}")

    print("\n")


def test_query_stream():
    """测试流式查询（模拟前端 fetch）"""
    print("=" * 50)
    print("测试2: 流式查询")
    print("=" * 50)

    url = f"{API_BASE}/query"
    payload = {
        "query": "流式测试，请输出一个列表",
        "session_id": SESSION_ID,
        "is_stream": True
    }

    try:
        print(f"请求地址: {url}")
        print(f"请求参数: {json.dumps(payload, ensure_ascii=False, indent=2)}")

        # 流式请求
        response = requests.post(
            url,
            json=payload,
            headers={"Content-Type": "application/json"},
            stream=True,
            timeout=30
        )

        print(f"\n状态码: {response.status_code}")

        if response.status_code == 200:
            print("开始接收流式数据:")
            print("-" * 30)

            # 接收流式数据
            for chunk in response.iter_content(chunk_size=None, decode_unicode=True):
                if chunk:
                    # 处理 Server-Sent Events (SSE) 格式
                    if chunk.startswith("data: "):
                        data = chunk[6:].strip()  # 去掉 "data: " 前缀
                        if data and data != "[DONE]":
                            try:
                                json_data = json.loads(data)
                                print(f"收到: {json.dumps(json_data, ensure_ascii=False)}")
                            except json.JSONDecodeError:
                                print(f"收到原始数据: {data}")
                    else:
                        print(f"其他数据: {chunk}")

            print("-" * 30)
            print("✅ 流式接口测试通过！")
        else:
            print(f"❌ 请求失败: {response.text}")

    except requests.exceptions.ConnectionError:
        print("❌ 连接失败！请确认服务是否在 8001 端口运行")
    except Exception as e:
        print(f"❌ 错误: {e}")

    print("\n")


def test_health():
    """健康检查"""
    print("=" * 50)
    print("测试0: 健康检查")
    print("=" * 50)

    try:
        response = requests.get(f"{API_BASE}/health", timeout=5)
        print(f"状态码: {response.status_code}")
        if response.status_code == 200:
            print(f"响应: {response.json()}")
            print("✅ 服务正常运行")
        else:
            print(f"❌ 服务异常: {response.status_code}")
    except Exception as e:
        print(f"❌ 连接失败: {e}")

    print("\n")


def test_browser_fetch_simulation():
    """模拟浏览器 fetch 请求"""
    print("=" * 50)
    print("测试3: 模拟浏览器 fetch")
    print("=" * 50)

    url = f"{API_BASE}/query"

    # 模拟浏览器请求头
    headers = {
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Origin": "http://127.0.0.1:8001",
    }

    payload = {
        "query": "你好，我是测试用户",
        "session_id": "browser_test_session",
        "is_stream": False
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        print(f"状态码: {response.status_code}")
        if response.status_code == 200:
            print(f"响应: {json.dumps(response.json(), ensure_ascii=False, indent=2)}")
            print("✅ 模拟浏览器请求成功！")
        else:
            print(f"❌ 请求失败: {response.text}")
    except Exception as e:
        print(f"❌ 错误: {e}")

    print("\n")


if __name__ == "__main__":
    print("\n🚀 开始测试知识库查询接口")
    print(f"📍 API地址: {API_BASE}")
    print("-" * 50)

    # 先检查服务是否正常
    test_health()

    # 测试非流式
    test_query_non_stream()

    # 测试流式
    test_query_stream()

    # 模拟浏览器
    test_browser_fetch_simulation()

    print("=" * 50)
    print("✅ 所有测试完成！")
    print("=" * 50)