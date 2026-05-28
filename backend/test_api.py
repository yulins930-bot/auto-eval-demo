"""
API 集成测试脚本
演示如何使用真实数据和 API Key 调用平台
"""

import requests
import json
import os

BASE_URL = "http://localhost:8000/api/tasks"

# 测试数据
TEST_DATA = {
    # T001: 中文错别字识别
    "task_name": "中文错别字识别",
    "subject": "语文",
    "task_type": "verification",
    "description": "识别学生手写答案中的错字和别字",

    "data": {
        "file_path": "backend/test_data.xlsx",
        "file_format": "excel",
        "data_type": "text_only",
        "columns": {
            "primary_content": "student_answer",
            "context": ["correct_answer"],
            "ground_truth": "human_judgment"
        }
    },

    "reference": {
        "type": "plain",
        "column": "correct_answer"
    },

    "output": {
        "format": "judge_abc",
        "mode": "single"
    },

    "model_settings": {
        "provider": "google",
        "model_name": "gemini-3.0-flash",
        "api_key": "",  # 用户需要填入真实的 API Key
        "api_endpoint": None,
        "temperature": 0.0,
        "max_tokens": 256
    },

    "execution": {
        "max_rows": 5,
        "concurrency": 1,
        "skip_completed": False
    },

    "validate_with_sample": True
}


def test_understand_task():
    """测试 /understand 端点"""
    print("=" * 60)
    print("测试 /api/tasks/understand")
    print("=" * 60)

    # 检查 API Key
    if not TEST_DATA["model_settings"]["api_key"]:
        print("\n错误: 需要提供 API Key")
        print("请修改 test_api.py 中的 model_settings.api_key")
        print("\n示例:")
        print("  Google Gemini: https://ai.google.dev/ -> 获取 API Key")
        print("  OpenAI: https://platform.openai.com/api-keys")
        return

    # 检查数据文件
    data_file = TEST_DATA["data"]["file_path"]
    if not os.path.exists(data_file):
        print(f"\n错误: 数据文件不存在 {data_file}")
        return

    print(f"\n数据文件: {data_file}")
    print(f"模型提供商: {TEST_DATA['model_settings']['provider']}")
    print(f"模型名称: {TEST_DATA['model_settings']['model_name']}")
    print(f"样本测试: {TEST_DATA['validate_with_sample']}")

    # 调用 API
    try:
        print("\n发送请求到 /understand...")
        response = requests.post(
            f"{BASE_URL}/understand",
            json=TEST_DATA,
            timeout=60
        )

        print(f"状态码: {response.status_code}")

        if response.status_code == 200:
            result = response.json()
            print("\n响应内容:")
            print(json.dumps(result, indent=2, ensure_ascii=False))

            # 显示关键信息
            if result.get("status") == "understood":
                print("\n成功! 任务已理解")
                task_id = result.get("task_id")
                print(f"任务 ID: {task_id}")

                if result.get("sample_validation"):
                    print("\n样本测试结果:")
                    sample = result["sample_validation"]
                    print(f"  测试行数: {sample.get('rows_tested')}")
                    print(f"  成功行数: {sample.get('success_count')}")
                    print(f"  成功率: {sample.get('success_rate'):.1%}")
        else:
            print(f"\n错误: {response.text}")

    except requests.exceptions.ConnectionError:
        print("\n错误: 无法连接到 API 服务器")
        print("请确保 API 在运行: python main.py")
    except Exception as e:
        print(f"\n错误: {e}")


def test_with_custom_key():
    """使用自定义 API Key 进行测试"""
    import sys

    print("\n" + "=" * 60)
    print("使用自定义 API Key 进行测试")
    print("=" * 60)

    api_key = input("\n请输入 API Key (或按 Enter 跳过): ").strip()

    if not api_key:
        print("已跳过自定义测试")
        return

    provider = input("请输入提供商 (google/openai/doubao/glm): ").strip().lower()
    if provider not in ["google", "openai", "doubao", "glm"]:
        print("不支持的提供商")
        return

    TEST_DATA["model_settings"]["api_key"] = api_key
    TEST_DATA["model_settings"]["provider"] = provider

    # 更新模型名称
    model_names = {
        "google": "gemini-3.0-flash",
        "openai": "gpt-5.2",
        "doubao": "doubao-seed-2-0-pro",
        "glm": "glm-4-flash"
    }
    TEST_DATA["model_settings"]["model_name"] = model_names[provider]

    test_understand_task()


if __name__ == "__main__":
    # 检查 API 是否在运行
    try:
        response = requests.get("http://localhost:8000/health", timeout=2)
        if response.status_code == 200:
            print("API 服务器正在运行\n")
        else:
            print("API 服务器可能不在运行")
    except:
        print("错误: API 服务器未运行")
        print("请启动 API: python main.py\n")
        exit(1)

    # 菜单
    print("\n选择测试模式:")
    print("1. 使用示例 API Key 进行基本测试 (需要编辑 test_api.py)")
    print("2. 输入 API Key 进行完整测试")
    print("0. 退出")

    choice = input("\n请选择 (0-2): ").strip()

    if choice == "1":
        test_understand_task()
    elif choice == "2":
        test_with_custom_key()
    else:
        print("已退出")
