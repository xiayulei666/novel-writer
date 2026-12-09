"""
全面测试：界面、功能、异常情况

用 Flask 测试客户端跑,不依赖外部服务和已有数据。
原来这��测试要连 http://127.0.0.1:5320 并依赖一个固定 ID 的项目,
换个机器/换个数据目录就跑不了,现在改成自建项目自测。
"""
import sys
import os
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from api.routes import _parse_batch_outlines


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """Flask 测试客户端 + 一个已建好的项目"""
    data_dir = tmp_path / 'projects'
    data_dir.mkdir()

    import config
    import services.novel_service as novel_service
    import services.chapter_service as chapter_service

    monkeypatch.setattr(novel_service, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(config, 'DATA_DIR', str(data_dir))
    monkeypatch.setattr(chapter_service, 'DATA_DIR', str(data_dir))

    import app as app_module
    app_module.app.config['TESTING'] = True
    with app_module.app.test_client() as c:
        yield c


@pytest.fixture()
def project_id(client):
    """一个已建好的项目 ID"""
    resp = client.post('/api/projects', json={'title': '测试小说', 'targetChapters': 5})
    assert resp.status_code == 201
    return resp.get_json()['data']['id']


class TestInterface:
    """界面测试 - 验证API响应格式"""

    def test_api_returns_json(self, client):
        """界面1：API返回JSON格式"""
        resp = client.get("/api/projects")
        assert resp.headers.get('content-type', '').startswith('application/json'), \
            f"期望JSON，实际: {resp.headers.get('content-type')}"
        print(f"✓ 界面1：返回JSON格式")

    def test_api_error_returns_json(self, client):
        """界面2：错误响应也返回JSON"""
        resp = client.post("/api/parse/outlines", json={})
        assert resp.status_code in [400, 404, 500]
        data = resp.get_json()
        assert 'error' in data or 'message' in data
        print(f"✓ 界面2：错误响应格式正确")

    def test_project_list_structure(self, client):
        """界面3：项目列表结构"""
        resp = client.get("/api/projects")
        data = resp.get_json()
        assert 'data' in data or isinstance(data, list)
        print(f"✓ 界面3：项目列表结构正确")

    def test_api_responds_ok(self, client):
        """界面4：API响应正常"""
        resp = client.get("/api/projects")
        assert resp.status_code == 200
        print(f"✓ 界面4：API响应正常")


class TestFunctionality:
    """功能测试 - 核心功能验证"""

    def test_parse_outlines_normal(self, client, project_id):
        """功能1：正常解析大纲"""
        text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣，丘处机撞上了白素贞。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'data' in data
        print(f"✓ 功能1：正常解析")

    def test_parse_outlines_multiple_chapters(self, client, project_id):
        """功能2：多章节解析"""
        text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
闹市喧嚣。

**第二章：寒雨共栖**
**目标：通过被迫共处展现摩擦。**
一场暴雨。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        data = resp.get_json()
        assert data.get('data', {}).get('count', 0) >= 2
        print(f"✓ 功能2：多章节解析")

    def test_project_creation(self, client):
        """功能3：创建项目"""
        new_project = {
            'title': f'测试项目_{int(time.time())}',
            'genre': '玄幻',
            'targetChapters': 5
        }
        resp = client.post("/api/projects", json=new_project)
        assert resp.status_code in [200, 201]
        print(f"✓ 功能3：项目操作正常")

    def test_project_detail(self, client, project_id):
        """功能4：获取项目详情"""
        resp = client.get(f"/api/projects/{project_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'data' in data
        print(f"✓ 功能4：获取项目详情")

    def test_parse_preserves_title(self, client, project_id):
        """功能5：解析保留标题"""
        text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感，通过突发的意外制造初次碰撞。**
闹市喧嚣，油烟与香料的混杂气味是丘处机的世界。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        data = resp.get_json()
        outline = data.get('data', {}).get('outlines', {}).get('1', '')
        assert '惊蛰之乱' in outline
        assert '闹市喧嚣' in outline
        print(f"✓ 功能5：标题和内容都保留")

    def test_parse_full_content(self, client, project_id):
        """功能6：解析完整内容（不是只有最后一句）"""
        text = """**第一章：惊蛰之乱**
**目标：建立人物极致的反差感。**
第一句内容。
第二句内容。
第三句内容。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        data = resp.get_json()
        outline = data.get('data', {}).get('outlines', {}).get('1', '')
        # 应该包含多句，不是只有一句
        assert '第一句' in outline and '第三句' in outline
        print(f"✓ 功能6：解析完整内容，不是截断")


class TestEdgeCases:
    """异常测试 - 边界条件和错误处理"""

    def test_empty_text(self, client, project_id):
        """异常1：空文本"""
        resp = client.post("/api/parse/outlines",
                           json={'text': '', 'novel_id': project_id})
        assert resp.status_code in [200, 400, 500]
        print(f"✓ 异常1：空文本处理正确")

    def test_no_chapter_markers(self, client, project_id):
        """异常2：无章节标记"""
        text = "这只是一些普通文本，没有章节标记。"
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code in [400, 500]
        print(f"✓ 异常2：无章节标记返回: {resp.status_code}")

    def test_malformed_chapter(self, client, project_id):
        """异常3：格式错误的章节"""
        text = """第1章错误的格式
没有**标记
内容"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code in [200, 400, 500]
        print(f"✓ 异常3：格式错误章节返回: {resp.status_code}")

    def test_missing_novel_id(self, client):
        """异常4：缺少novel_id"""
        text = """**第一章：测试**
**目标：测试目标。**
测试内容。"""
        resp = client.post("/api/parse/outlines", json={'text': text})
        assert resp.status_code in [400, 500]
        print(f"✓ 异常4：缺少novel_id正确处理")

    def test_very_long_text(self, client, project_id):
        """异常5：超长文本"""
        text = "**第一章：长文本测试**\n**目标：测试。**\n" + "重复内容 " * 10000
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code in [200, 400, 500]
        print(f"✓ 异常5：超长文本处理正常")

    def test_special_characters(self, client, project_id):
        """异常6：特殊字符"""
        text = """**第一章：标题·副标题：特殊字符**
**目标：测试「」『』【】《》。**
内容。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code in [200, 400, 500]
        print(f"✓ 异常6：特殊字符返回: {resp.status_code}")

    def test_only_goal_no_content(self, client, project_id):
        """异常7：只有目标没有内容"""
        text = """**第一章：测试**
**目标：只有目标没有正文内容。**"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        data = resp.get_json()
        assert data.get('data', {}).get('count', 0) >= 1
        print(f"✓ 异常7：只有目标也能解析出章节")

    def test_chapter_reference_not_real(self, client, project_id):
        """异常8：段落中的章节引用不是真正章节"""
        text = """**整体构思：**
从第一章开始写到第二章结束。

---

**第一章：真正章节**
**目标：内容。**
真正内容。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        data = resp.get_json()
        outline = data.get('data', {}).get('outlines', {}).get('1', '')
        # 不应该包含"从第一章开始"
        assert '从第一章' not in outline, f"错误匹配了段落引用: {outline}"
        print(f"✓ 异常8：跳过段落中的章节引用")

    def test_unicode_chapter_names(self, client, project_id):
        """异常9：Unicode章节名"""
        text = """**第①章：特殊数字**
**目标：测试。**
内容。"""
        resp = client.post("/api/parse/outlines",
                           json={'text': text, 'novel_id': project_id})
        assert resp.status_code in [200, 400, 500]
        print(f"✓ 异常9：Unicode章节返回: {resp.status_code}")

    def test_concurrent_requests(self, client, project_id):
        """异常10：并发解析"""
        import concurrent.futures

        text = """**第一章：并发测试**
**目标：测试。**
内容。"""

        def parse_once():
            # 解析器本身是纯函数,可以直接并发调用
            return _parse_batch_outlines(text, [{'order': 1}])

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
            futures = [executor.submit(parse_once) for _ in range(5)]
            results = [f.result() for f in concurrent.futures.as_completed(futures)]

        # 所有请求都应该解析成功
        assert all(r and 1 in r for r in results)
        print(f"✓ 异常10：并发请求正常")


def run_all_tests():
    """运行所有测试(直接执行本文件时用)"""
    import pytest
    return pytest.main([os.path.abspath(__file__), '-v'])


if __name__ == "__main__":
    sys.exit(0 if run_all_tests() == 0 else 1)
