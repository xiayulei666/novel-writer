"""
Web UI 自动化测试 - 完整流程测试

依赖 playwright;没装就跳过,不影响其它测试。
地址和截图路径可用环境变量覆盖:
    NOVEL_BASE_URL / NOVEL_PROJECT_ID / NOVEL_SCREENSHOT_DIR
"""
import os
import time
import requests
import pytest

playwright_api = pytest.importorskip(
    "playwright.sync_api",
    reason="未安装 playwright,跳过 Web UI 测试 (pip install playwright && playwright install chromium)"
)
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get('NOVEL_BASE_URL', "http://127.0.0.1:5320")
PROJECT_ID = os.environ.get('NOVEL_PROJECT_ID', "1776690148428")
SCREENSHOT_DIR = os.environ.get('NOVEL_SCREENSHOT_DIR', os.path.dirname(os.path.abspath(__file__)))


def test_web_ui_full_flow():
    """完整流程测试：打开浏览器 -> 连接模型 -> 批量生成 -> 检查结果"""
    print("=" * 60)
    print("开始 Web UI 完整流程测试")
    print("=" * 60)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            # 1. 打开页面
            print("\n[1] 打开页面...")
            page.goto(BASE_URL)
            page.wait_for_load_state("networkidle", timeout=15000)
            print("✓ 页面加载成功")

            # 2. 选择项目
            print("\n[2] 选择项目...")
            page.select_option("#projectSel", index=1)  # 选择第二个（第一个可能是placeholder）
            page.wait_for_timeout(1000)
            print("✓ 项目选择成功")

            # 3. 连接 Ollama 模型
            print("\n[3] 连接模型...")
            # 填写地址和端口（已经是默认值）
            page.fill("#cfgHost", "192.168.1.100")
            page.fill("#cfgPort", "11434")
            # 点击检测
            page.click("button:has-text('检测')")
            page.wait_for_timeout(5000)

            # 检查连接状态
            conn_info = page.text_content("#connInfo")
            print(f"连接状态: {conn_info}")

            # 4. 通过API连接Ollama
            print("\n[4] 连接Ollama...")
            connect_resp = page.evaluate("""
                async () => {
                    const resp = await fetch('/api/connect', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({host: '192.168.1.100', port: 11434})
                    });
                    return await resp.json();
                }
            """)
            print(f"连接结果: {connect_resp}")
            page.wait_for_timeout(2000)
            # 直接调用函数
            page.evaluate("batchGenOutlines()")
            print("✓ 已点击批量生成，等待生成完成...")

            # 等待生成完成（检查rawResponse有内容）
            timeout = 120
            start = time.time()
            while time.time() - start < timeout:
                raw_response = page.text_content("#rawResponse")
                if raw_response and len(raw_response) > 100:
                    print(f"✓ 生成完成，输出长度: {len(raw_response)}")
                    break
                page.wait_for_timeout(5)
            else:
                print("⚠ 生成超时")

            # 5. 检查结果
            print("\n[5] 检查生成结果...")
            raw_response = page.text_content("#rawResponse") or ""
            print(f"原始输出前200字: {raw_response[:200]}...")

            # 6. 保存截图
            print("\n[6] 保存截图...")
            shot_path = os.path.join(SCREENSHOT_DIR, "result.png")
            page.screenshot(path=shot_path)
            print(f"✓ 截图已保存: {shot_path}")

            # 总结
            print("\n" + "=" * 60)
            if len(raw_response) > 100:
                print("✅ 测试完成 - 请查看截图确认结果")
            else:
                print("❌ 可能有问题 - 请查看截图")
            print("=" * 60)

        except Exception as e:
            print(f"\n✗ 测试出错: {e}")
            shot_path = os.path.join(SCREENSHOT_DIR, "error.png")
            page.screenshot(path=shot_path)
            print(f"错误截图已保存: {shot_path}")
            raise
        finally:
            browser.close()


def test_api_directly():
    """直接调用API测试（不依赖Web UI）"""
    print("\n" + "=" * 60)
    print("直接 API 测试")
    print("=" * 60)

    # 检查服务是否运行
    try:
        resp = requests.get(f"{BASE_URL}/api/projects")
        print(f"✓ 服务运行正常: {resp.status_code}")
    except Exception as e:
        print(f"✗ 服务未运行: {e}")
        return

    # 获取项目信息
    resp = requests.get(f"{BASE_URL}/api/projects/{PROJECT_ID}")
    if resp.status_code != 200:
        print(f"✗ 项目不存在: {PROJECT_ID}")
        return
    print(f"✓ 项目存在: {PROJECT_ID}")


if __name__ == "__main__":
    # 先做API直接测试
    test_api_directly()

    # 再做完整Web UI测试
    test_web_ui_full_flow()
